# Deploying on one Ubuntu server

The whole app runs on one server with Docker Compose (files in [deploy/](deploy/)):

| Service | What it is | Open to the internet? |
|---|---|---|
| `web` | Caddy: HTTPS certificate, one password for the whole site, the built frontend | yes, ports 80 and 443 (the only ones) |
| `p6-extract` | schedule import service (Python 3.11 + Java 21), served under `/schedule-api/` | no |
| `ai-gateway` | AI gateway, served under `/ai-api/`; runs `init-db` on every start | no |
| `db` | PostgreSQL 16 for the gateway | no |

Caddy removes the prefix before forwarding: `https://<site>/schedule-api/api/projects` reaches
p6-extract as `/api/projects`, and `/ai-api/...` reaches the gateway the same way. The frontend is
built with these relative addresses, so it works on any domain.

Data lives in Docker named volumes: `schedule-storage` (uploads and projects), `db-data` (the
database), and `caddy-data` (the certificates). Updating or rebuilding keeps them.

Replace these placeholders everywhere below:

- `203.0.113.10`: your server's public IPv4 address
- `203-0-113-10.sslip.io`: the same address with dashes, plus `.sslip.io` (step 6)

## About the address (sslip.io)

There is no domain yet, so the site uses [sslip.io](https://sslip.io), a free public DNS service.
It answers any name that contains an IP address with that address:
`203-0-113-10.sslip.io` → `203.0.113.10`. That gives the server a real name, so Caddy can get a
free, trusted HTTPS certificate from Let's Encrypt for it.

- Only the DNS lookup goes through sslip.io. Your pages and data travel directly between the browser
  and your server.
- If sslip.io is down, the name stops working until it is back. The server and data are not affected.
- If the server's IP changes, the name changes too. Put the new name in `DOMAIN` (step 7) and run
  `docker compose up -d` again.
- Later, with a real domain, point its DNS A record at the server, put it in `DOMAIN` and run
  `docker compose up -d`. Caddy gets a certificate for it by itself.

## 0. Before you start (on your PC)

1. Commit and push this repository, including `deploy/` and this file. The server downloads the code
   from GitHub. `deploy/.env` is git-ignored and never pushed.
2. You need an SSH key. In PowerShell, check for one with `Get-Content $HOME\.ssh\id_ed25519.pub`. If
   there is none, run `ssh-keygen -t ed25519` and press Enter at each question. The `.pub` file is
   the public half; you can share it. Never share the file without `.pub`.

## 1. Create the server

Use any cloud provider (for example DigitalOcean, Hetzner, Vultr or AWS Lightsail). When creating
the server, choose:

- **Image:** Ubuntu 24.04 LTS
- **Size:** 2 vCPU, 4 GB RAM, 50 GB disk. 2 GB RAM is the minimum: Java, Python, PostgreSQL and the
  first build all need memory.
- **Authentication:** SSH key. Paste the contents of your `id_ed25519.pub`.
- **Firewall** (if the provider has one): allow inbound TCP **22**, **80** and **443** only.

Write down the server's public IPv4 address.

## 2. First login and a normal user

In PowerShell on your PC:

```bash
ssh root@203.0.113.10
```

Type `yes` the first time. Some providers log you in as `ubuntu` instead of `root`; then put `sudo`
before the commands below.

Update the system, then create a user called `deploy` that you will use from now on:

```bash
apt update && apt upgrade -y
adduser deploy                     # choose a password; press Enter for the other questions
usermod -aG sudo deploy
mkdir -p /home/deploy/.ssh
cp ~/.ssh/authorized_keys /home/deploy/.ssh/
chown -R deploy:deploy /home/deploy/.ssh
chmod 700 /home/deploy/.ssh && chmod 600 /home/deploy/.ssh/authorized_keys
exit
```

Log in again as `deploy`. Every later step runs as this user:

```bash
ssh deploy@203.0.113.10
```

## 3. Open only ports 22, 80 and 443

```bash
sudo ufw allow 22/tcp
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable                    # answer y
sudo ufw status                    # shows 22, 80 and 443 (and their v6 versions) as ALLOW
```

Docker opens the ports of published containers past `ufw`. In this setup only Caddy publishes
ports (80 and 443); the database and both APIs have none, so nothing else is reachable from outside.

## 4. Install Docker

These are Docker's official steps for Ubuntu:

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl git
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}") stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker deploy
exit
```

Log in again (`ssh deploy@203.0.113.10`) so the `docker` group takes effect, then check:

```bash
docker run --rm hello-world        # prints "Hello from Docker!"
docker compose version
```

## 5. Download the code (private repository)

The repository is private, so the server needs its own read-only key (a GitHub "deploy key"):

```bash
ssh-keygen -t ed25519 -C "sarawak-water server" -f ~/.ssh/id_ed25519 -N ""
cat ~/.ssh/id_ed25519.pub
```

Copy the line that starts with `ssh-ed25519`. On GitHub, open the repository → **Settings** →
**Deploy keys** → **Add deploy key**. Title `server`, paste the key, leave **Allow write access**
unticked, then **Add key**.

Back on the server:

```bash
ssh -T git@github.com              # type yes; it says "You've successfully authenticated"
git clone git@github.com:danial20021212/sarawak-water-pms.git ~/sarawak-water-pms
cd ~/sarawak-water-pms/deploy
```

## 6. Work out the site's address

Take the server's IP, replace the dots with dashes and add `.sslip.io`:
`203.0.113.10` → `203-0-113-10.sslip.io`. Check that it points at the server:

```bash
getent hosts 203-0-113-10.sslip.io    # prints 203.0.113.10
```

## 7. Fill in deploy/.env

```bash
cd ~/sarawak-water-pms/deploy
cp .env.example .env
chmod 600 .env                     # only you can read it: it holds the secrets
```

Make the values you need:

```bash
openssl rand -hex 24                                  # copy: the database password
docker run --rm -it caddy:2 caddy hash-password       # type the site password twice; copy the hash
```

Open the file with `nano .env` and set:

| Line | Value |
|---|---|
| `DOMAIN=` | `203-0-113-10.sslip.io` |
| `BASIC_AUTH_USER=` | the login name, for example `sarawak` |
| `BASIC_AUTH_HASH='...'` | the hash from `caddy hash-password` (starts with `$2a$`). Keep the single quotes. |
| `DB_PASSWORD=` | the output of `openssl rand -hex 24` |
| `ANTHROPIC_API_KEY=` | your Claude API key (the AI features answer with an error without it) |

Save with **Ctrl+O**, **Enter**, then close with **Ctrl+X**. Keep a copy of the site password and of
`.env` in your password manager. Without `DB_PASSWORD`, a database backup can still be restored into
a new database, but the running one can't be reached.

## 8. Start

```bash
cd ~/sarawak-water-pms/deploy
docker compose up -d --build
```

The first build takes 5–15 minutes. Then check:

```bash
docker compose ps                  # db, p6-extract and ai-gateway "healthy"; web "running"
docker compose logs web | grep -i "certificate obtained"
```

Open `https://203-0-113-10.sslip.io` in a browser. It asks for the login from step 7, then shows
the app. If the certificate line doesn't appear after a few minutes, see [Problems](#problems).

## 9. Load the demo data (empty server only)

```bash
docker compose --profile seed run --rm seed
```

It loads three projects and gives `demo-officer`, `demo-manager` and `demo-contractor` access to
all three (`demo-admin` sees every project anyway):

| Project | Versions |
|---|---|
| Cleopatra | v1 `cleopatra elmohandesen.xer`, v2 `cleopatra v2.xer` |
| construction-build | v1 `construction-build.mpp`, v2 `construction-build.xml` |
| Cleopatra review demo | v1 and v2 as above, v3 `cleopatra v3 DEMO-modified.xer` |

Running it again does not load a project twice; it ends with `Seed done.`

**Important:** the user picker in the app is a demo. Anyone who has the site password can choose
any user, including the ones that approve and reject. The site password is the only real
protection, so give it only to people who may do all of that.

## 10. Update to a new version of the code

Make a backup first (step 11), then:

```bash
cd ~/sarawak-water-pms
git pull
cd deploy
docker compose up -d --build       # rebuilds and restarts what changed; data volumes are kept
docker image prune -f              # removes old, unused images
```

The gateway updates its database tables by itself when it starts (`init-db`). If you changed
`.env`, `docker compose up -d` applies it.

## 11. Back up

```bash
bash ~/sarawak-water-pms/deploy/backup.sh
```

This writes two files into `~/backups`: `gateway-<date_time>.sql.gz` (the database) and
`storage-<date_time>.tar.gz` (uploaded schedules and projects). Backups older than 14 days are
deleted; the script prints each file it deletes.

Back up every night at 02:30: run `crontab -e` (choose `nano` if asked), add this line, save:

```
30 2 * * * bash /home/deploy/sarawak-water-pms/deploy/backup.sh >> /home/deploy/backups/backup.log 2>&1
```

A backup on the same server is lost with the server. Copy the files to your PC now and then. In
PowerShell on your PC:

```bash
scp "deploy@203.0.113.10:backups/*.gz" .
```

## 12. Restore a backup

**This replaces the current data with the backup.** Use the two files from the same run:

```bash
cd ~/sarawak-water-pms/deploy
docker compose stop web ai-gateway p6-extract
gunzip -c ~/backups/gateway-2026-12-15_0230.sql.gz | docker compose exec -T db psql -q -U gateway -d gateway
docker compose run --rm --no-deps -T p6-extract sh -c 'rm -rf /data/storage/* && tar -xzf - -C /data/storage' < ~/backups/storage-2026-12-15_0230.tar.gz
docker compose up -d
```

## Useful commands

All of them run in `~/sarawak-water-pms/deploy`:

| Command | What it does |
|---|---|
| `docker compose ps` | state of each service |
| `docker compose logs -f ai-gateway` | follow a service's log (Ctrl+C stops following) |
| `docker compose restart ai-gateway` | restart one service |
| `docker compose down` | stop everything (data is kept) |
| `docker compose up -d` | start everything again |

The API pages are behind the same password: `https://<site>/schedule-api/docs` and
`https://<site>/ai-api/docs`.

**Never** run `docker compose down -v` or `docker volume rm`: that deletes the data volumes.

To change the site password, make a new hash (step 7), put it in `.env`, then run
`docker compose up -d`.

## Problems

- **No certificate / the browser warns.** Check that ports 80 and 443 are open in the provider's
  firewall and in `ufw` (step 3), and that `getent hosts` (step 6) prints the server's IP. Then
  read `docker compose logs web`. Let's Encrypt limits how many certificates it issues per week,
  and many people use sslip.io. If Caddy reports a rate limit, it keeps retrying by itself; wait and
  check the log again later. Never delete the `caddy-data` volume, or Caddy has to ask again.
- **A service is not healthy.** `docker compose logs <service>` shows why. A wrong `DB_PASSWORD`
  shows in the `ai-gateway` log. Changing `DB_PASSWORD` after the first start doesn't change the
  database's own password, which is set once when the volume is created.
- **The build fails while downloading.** That's usually a slow network; run
  `docker compose up -d --build` again.
- **The AI features answer with an error.** Check `ANTHROPIC_API_KEY` in `.env`, then run
  `docker compose up -d`.

## Testing on another computer

The stack can run next to other containers under its own project name and ports, with its own
env file (for example `DOMAIN=localhost`, `HTTP_PORT=8180`, `HTTPS_PORT=8543`):

```bash
cd deploy
docker compose -p swdeploytest --env-file /path/to/test.env up -d --build
docker compose -p swdeploytest --env-file /path/to/test.env --profile seed run --rm seed
docker compose -p swdeploytest --env-file /path/to/test.env down -v   # removes only that project's volumes
```

With `DOMAIN=localhost`, Caddy uses its own local certificate, so the browser shows a warning.
