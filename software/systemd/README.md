# systemd appliance deployment

These are sanitized templates based on the tested Raspberry Pi prototype. They are not ready to install unchanged.

## Render the templates

Copy each `.service.example` file to a working `.service` file and replace:

- `@LANTERN_USER@` — the unprivileged account that runs Lantern
- `@USER_HOME@` — that account's home directory
- `@SOFTWARE_DIR@` — the absolute path to this repository's `software/` directory

Verify that no replacement tokens remain:

```bash
grep -R '@[A-Z_]*@' *.service
```

Review the backend's `--host 0.0.0.0` binding. The application does not currently provide authentication; limit network reachability or place it behind an appropriate authenticated proxy.

## Install

After rendering and reviewing both files:

```bash
sudo install -m 0644 lantern-backend.service /etc/systemd/system/lantern-backend.service
sudo install -m 0644 lantern-display.service /etc/systemd/system/lantern-display.service
sudo systemd-analyze verify /etc/systemd/system/lantern-backend.service /etc/systemd/system/lantern-display.service
sudo systemctl daemon-reload
sudo systemctl disable --now getty@tty1.service
sudo systemctl enable --now lantern-backend.service lantern-display.service
```

## Verify

```bash
systemctl is-enabled lantern-backend.service lantern-display.service
systemctl is-active lantern-backend.service lantern-display.service
curl -fsS http://127.0.0.1:8000/api/health
```

## Known limitation

The prototype's environment-specific pointer relocation command was removed from the public template because it depended on a hard-coded user ID and still left the cursor partially visible. The display route sets `cursor: none`, but complete cursor suppression on the physical projector remains a TODO.
