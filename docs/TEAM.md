# The team dashboard

One place where everyone sees how safe each agent is, how that changed, and what went wrong. It only stores results. Tests run next to your agent, so the dashboard never needs an AI key or access to your systems.

## Start it

On your own computer:

```
pip install forkodds
forkodds team
```

It prints a link. Whoever opens it makes the first account and becomes the admin. Everything is kept in the folder `forkodds-team`, or the one you name with `--data`.

On a server, with https, in a copy of [the repository](https://github.com/prasukdurugkar/forkodds):

```
echo "FORKODDS_ADDRESS=forkodds.example.com" > .env
docker compose up -d
docker compose logs dashboard
```

The address must already point to the server, and ports 80 and 443 must be open. Caddy gets the certificate by itself.

If you use your own server for https, start the dashboard with `forkodds team --https` behind it. Only do that when nothing but that server can reach the dashboard's port, because it then trusts what that server says about visitors. Your server has to pass on `Host` and add the visitor's address to `X-Forwarded-For`. In nginx:

```
proxy_set_header Host $host;
proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
```

## Send results

1. Make a token on the **Tokens** page.
2. Give your build system `FORKODDS_TEAM_URL` and `FORKODDS_TEAM_TOKEN`.
3. Run `forkodds test --send`.

The access is checked before the test starts, so a wrong token doesn't cost you a whole test. A report holds your agent's instructions and the conversations that went wrong, so treat the dashboard as confidential.

## Who can do what

| | Viewer | Member | Admin |
|---|---|---|---|
| Read and compare results | Yes | Yes | Yes |
| Make tokens, and delete their own | | Yes | Yes |
| Invite and remove people, change roles | | | Yes |
| Delete results, read the activity list | | | Yes |

ForkOdds sends no email. Inviting somebody gives you a link to send them. Removing somebody signs them out at once and ends their tokens.

## Look after it

| Task | How |
|---|---|
| Back up | `forkodds team --back-up copy.db`. Works while it runs |
| Restore | Stop it, then `forkodds team --restore copy.db`. What was there before is kept in the same folder |
| The only admin lost their password | `forkodds team --new-link their@email`, on the server |
| Check that it is alive | `GET /healthz`. It answers with 503 if the database can't be read or written |
| Update | Get the new version and run `docker compose up -d --build` |

If you chose another data folder, add `--data` and its name.

In Docker:

```
docker compose exec dashboard forkodds team --data /data --back-up /data/copy.db
docker compose cp dashboard:/data/copy.db .

docker compose stop dashboard
docker compose run --rm dashboard --restore /data/copy.db
docker compose start dashboard
```

## How it is protected

- Passwords are stored as scrypt fingerprints. Tokens, sessions and invitations are stored only as SHA-256 fingerprints, so a stolen database doesn't let anyone in.
- After 8 wrong passwords for one person from one address, that address has to wait 15 minutes. After 40, the person or the address has to wait altogether.
- Sign-in cookies can't be read by scripts, and aren't sent from other websites.
- Reports are shown in a sandbox where no script can run.
- Every change to people, tokens and results is written to the activity list.
- A new password ends all sign-ins of that person. Their tokens keep working, so that builds don't stop. If somebody else may have had the password, delete the tokens too.

**Not included:** single sign-on, two-step sign-in, separate permissions for each project, and more than one server for the same data. One server with SQLite is plenty for a team, since a result arrives only when a test ends.
