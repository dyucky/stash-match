# To do

## Accounts

- [ ] **Create new users.** Let other people have their own accounts. Accounts, sessions and
      search history are already stored per user, and `Accounts.create` in `app/auth.py` can add
      one. Still needed: a way for the owner to add and remove people, and for people to change
      their own password. The create-account page only makes the first account until then.
- [ ] **Make each user use their own Ravelry keys.** Today every search uses the one set in
      `.env`. Still needed: a settings page to enter keys, encrypted storage for them, a
      `RavelryClient` (and cache) per user, and a clear message when a user has no keys yet.

## Hosting

- [ ] **Host the container at dyucky.com/stash-match.** The site already runs in Docker, and its
      pages use relative addresses, so they work under a path. Still needed: a server to run the
      container and keep its `data` volume, a DNS record for dyucky.com, and an HTTPS proxy that
      removes `/stash-match` from the address and redirects `/stash-match` to `/stash-match/`.
