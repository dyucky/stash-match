# To do

## Accounts

- [x] **Create new users.** The owner (the first account) adds accounts on the Accounts page,
      with a username, email address and password, and is emailed about each one.
- [ ] **Manage accounts.** Still needed: removing accounts, and letting people change their own
      password. Until then, `scripts/set_login.py` resets the owner's password only.
- [ ] **Open sign-up to others, if wanted.** Today only the owner can add accounts, because every
      account searches with the owner's Ravelry keys. Opening it needs the item below first.
- [ ] **Make each user use their own Ravelry keys.** Today every search uses the one set in
      `.env`. Still needed: a settings page to enter keys, encrypted storage for them, a
      `RavelryClient` (and cache) per user, and a clear message when a user has no keys yet.

## Hosting

- [ ] **Host the container at dyucky.com/stash-match.** The site already runs in Docker, and its
      pages use relative addresses, so they work under a path. Still needed: a server to run the
      container and keep its `data` volume, a DNS record for dyucky.com, and an HTTPS proxy that
      removes `/stash-match` from the address and redirects `/stash-match` to `/stash-match/`.
