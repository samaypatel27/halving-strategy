# .github

Jobs that GitHub runs automatically for this project.
`tests.yml` runs all the tests every time code is pushed.
`update-data.yml` downloads the latest prices every day at 00:30 UTC, checks them, and saves them to the separate `data` branch (checked out into `backend/data/` while it runs); if anything goes wrong, the job fails and GitHub sends an email.
