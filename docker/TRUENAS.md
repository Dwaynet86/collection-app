# Running on TrueNAS SCALE

The image is built by GitHub (Actions) every time you push to `main`, and published to GitHub Container Registry.
The app on TrueNAS pulls the newest image every time it starts. Your data lives in two datasets, so updating never touches it.

## One-time setup

1. **GitHub:** merge to `main`. Open the repo's **Actions** tab and wait for "Build and publish image" to go green
   (the first build downloads the background-removal model, so it takes a few minutes).
2. **Make the image pullable.** On GitHub open your profile -> **Packages** -> `collection-app` -> **Package settings** ->
   **Change visibility -> Public**. (The image has no secrets in it: those live only in your TrueNAS app. If you must keep it private,
   TrueNAS needs a GitHub token with `read:packages` to pull it.)
3. **TrueNAS: create two datasets** (Datasets -> Add Dataset), for example under your apps pool:
   `tank/apps/collection/db` and `tank/apps/collection/uploads`. Plain defaults are fine.
4. **Edit `docker-compose.truenas.yml`:** fix the lines marked `CHANGE` (passwords, `SECRET_KEY`, dataset paths).
   Port `30081` is used so it doesn't clash with the Pokemon app on `30080`.
5. **TrueNAS: Apps -> Discover Apps -> Custom App -> Install via YAML.** Paste the file, name it `collection`, Save.
6. Open `http://<truenas-ip>:30081` and sign in with the `FIRST_ADMIN_USER` / `FIRST_ADMIN_PASSWORD` you set in the compose file.
   The first start creates the tables, that admin account and a "My Collection" (only while no users exist). Afterwards change the
   password in the app, then remove `FIRST_ADMIN_PASSWORD` from the app's config. Add other users from the Users page.

## Moving your existing collection from the Windows install

### Option A: the app's own backup

It carries items, trips, tags, costs, map pins and photos.
1. On the old install: **Maintenance -> Download full backup (ZIP)**.
2. On the new one: **Maintenance -> Import** and choose that ZIP.

Accounts, memberships and collection names are not part of a backup: recreate users on the Users page. Photos come across as
the version you see (a cut-out stays a cut-out); the saved originals behind cut-outs are not included.

### Option B: copy the whole database (keeps accounts and original photos)

The compose file uses PostgreSQL 18. A dump can only be restored into the same or a newer version, so make it with
PostgreSQL 18 (pgAdmin 4: right-click the database -> **Backup...**, Format **Custom**, or `pg_dump -Fc`).

1. Copy your old `uploads` folder (with `thumbs` and `originals`) into the `uploads` dataset, then run
   `chown -R 568:568` on it from the TrueNAS shell.
2. Install the app once so the database exists, then stop the **web** container only (leave **db** running).
3. Copy `collection.backup` somewhere the db container can see it (for example inside the `uploads` dataset), then in the
   TrueNAS shell run (container name may differ; list with `docker ps`):

   docker exec -i <db-container> pg_restore -U collection -d collection --clean --if-exists --no-owner < /mnt/tank/apps/collection/uploads/collection.backup

4. Start **web** again and log in with your old username and password. Delete `collection.backup` from the dataset afterwards.

## Updating

Push/merge to `main` -> wait for the green check -> in TrueNAS **stop and start** the app (or Edit -> Save). `pull_policy: always`
makes it fetch the new image on start, and the schema is brought up to date automatically.

To roll back, change `:latest` to an older tag shown on the package page (`sha-xxxxxxx`) and save.

## Background removal

It is built into the image and runs on the NAS CPU (about 3-8 seconds per photo, one at a time). No internet is needed at runtime.
Set `BACKGROUND_REMOVAL: "0"` to hide the option. To build a smaller image without it, run the workflow with the Dockerfile argument
`WITH_BGREMOVAL=0`.

## Backups

Snapshot the `collection` datasets (Data Protection -> Periodic Snapshot Tasks). Snapshots also keep the photo originals.
For a portable copy, use **Maintenance -> Download full backup** in the app.

## Behind HTTPS

Put Nginx Proxy Manager, Caddy or Traefik in front, then set `TRUST_PROXY: "1"` and `SESSION_COOKIE_SECURE: "1"`.
Backups can be hundreds of MB: allow large uploads (for example `client_max_body_size 600m;` in Nginx) and long timeouts for Maintenance -> Import.

## Notes

- The app runs one web worker with several threads on purpose: the login throttle and the background-removal queue are in memory.
  `WEB_WORKERS` / `WEB_THREADS` can be added to the environment if you really want to change that.
- `/healthz` is the container health check. It is public and only says whether the database answers.
