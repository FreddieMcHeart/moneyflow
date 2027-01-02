# MoneyFlow on Google Cloud

A Terraform module that puts MoneyFlow in your own Google Cloud project, open only to the
Google accounts you list.

**The list is not the only way in.** A grant of `roles/iap.httpsResourceAccessor` on the
project, folder or organization also lets an account in, and Terraform does not show it. To
list the grants at all these levels, once the project exists:

```sh
gcloud auth login
gcloud projects get-ancestors-iam-policy PROJECT_ID
```

## What it makes

- Turns on the APIs it needs. It never turns them off
- A Cloud Run service `moneyflow` (1 vCPU, 512 MiB, at most one instance)
- Identity-Aware Proxy in front of it: Google sign-in, only for `people`
- An Artifact Registry remote repository that pulls the image from ghcr.io
- A Firestore database for every name in `databases`, by default one, `moneyflow` (Enterprise
  edition, MongoDB access on) in `region`, with delete protection and 7 days of history
- A daily backup of the live database, `database`, kept `backup_days` days
- A log filter that drops the request log of the service, because it holds whole addresses
  with search text and category names. The app's own lines and the metrics stay
- With `checker_repository`: a sign-in for a GitHub workflow and its account
  `moneyflow-checker`, to [watch the backups](#watch-the-backups)
- A service account `moneyflow-app` for the service, with `roles/datastore.user` on that
  database only
- A Cloud Run job `moneyflow-setup` that creates the indexes, and the service account
  `moneyflow-setup` for it, with `roles/datastore.owner` on that database only
- A budget with email alerts
- With `bank_tokens`: one empty secret per name in Secret Manager, the service account
  `moneyflow-bank` that may read them and use one database, and an audit log of who reads
  a secret. Turns on the Secret Manager and Cloud Scheduler APIs. The module owns the whole
  audit setting of Secret Manager in the project: a setting made by hand there is overwritten,
  and it goes away with `bank_tokens`
- With `bank_load`: a Cloud Run job `moneyflow-bank` that loads the bank, a button in the
  app that starts it, and with `checker_repository` the right to list the job runs for its
  account
- With `bank_schedule`: a Cloud Scheduler job and its account `moneyflow-schedule`, which may
  start the bank job and nothing else

See [Load the bank](#load-the-bank).

## What it costs

- **A budget only sends email.** It does not stop spending. Alerts go to the billing
  account's admins and users at 50, 90 and 100 percent of `monthly_budget`, and when the
  forecast reaches 100 percent. Credits are not subtracted
- Cloud Run has a free monthly amount (180,000 vCPU-seconds, 360,000 GiB-seconds,
  2 million requests). With `min_instances = 0` light use stays inside it, and the first page
  after a quiet time takes about 6 seconds
- `min_instances = 1` costs about 10 USD a month
- Artifact Registry: 0.5 GiB free, then about 0.10 USD per GiB a month
- The cap on instances can be passed for a short time
- Firestore has a free daily amount (1 GiB stored, 50,000 read units, 40,000 write units).
  After it, reads and writes are billed per unit. With 2,400 transactions one load of This cycle
  is about 340 read units
- In `europe-west1`: backups cost 0.033 USD per GiB a month, the history 0.165 USD per GiB a
  month, and a restore 0.22 USD per GiB once
- The setup job runs once for each new version and each change of `database`, and uses the Cloud
  Run free amount

With the bank load, estimated:

- A run of 4.5 minutes is 270 CPU-seconds, so one a day is about 8,400 a month, of the 240,000
  free ones for jobs
- Cloud Scheduler gives 3 schedules free, this uses 1
- Secret Manager gives 6 secret versions free, one per token here. Each replaced token adds one
- A run reads the whole store a few times, about 700 read units each. The free daily reads
  belong to one database of a project, which may not be the live one. At most cents a month

Prices change. Check Google's pricing pages.

## You need

- A Google account
- git, [Terraform](https://developer.hashicorp.com/terraform/install) 1.6 or newer and the
  [Google Cloud CLI](https://cloud.google.com/sdk/docs/install)
- The Owner role on the project, and on the billing account a role that can make budgets: Billing
  Account Administrator or Billing Account Costs Manager
- A version from the [releases](https://github.com/FreddieMcHeart/moneyflow/releases), 0.60.0 or
  newer, that is also in the
  [list of images](https://github.com/FreddieMcHeart/moneyflow/pkgs/container/moneyflow)

## Before the first apply, in the console

Do these in order.

1. Create a project and link a billing account to it
2. In **APIs & Services > Library**, enable **Service Usage API** and **Cloud Resource
   Manager API**. Terraform needs them to turn on the others
3. Open **Google Auth Platform**. A new project shows **Get started** first: it asks for the app
   name, the support email, the audience and a contact email. Later the same settings are under
   **Branding** and **Audience**. Anyone who opens the address and is refused sees the support
   email. To keep yours private, use a Google group you own. For the audience choose
   **External**, leave the status at **Testing** and add every person from `people` as a test
   user. Publishing also works, but Google asks for a public home page and a privacy policy first
4. Under **Clients**, create a client of type **Web application**. Copy its id and secret.
   Then edit it and add this authorised redirect URI, with the id in place of `CLIENT_ID`:
   `https://iap.googleapis.com/v1/oauth/clientIds/CLIENT_ID:handleRedirect`
5. Only if a phone app has to sign in: create a second client of type **iOS** with the
   app's bundle id, and put its id in `programmatic_clients`

Google does not let Terraform create these clients.

## Inputs

| Input | Default | |
|---|---|---|
| `project_id` | none | the project of step 1: its ID, not its name |
| `billing_account` | none | `XXXXXX-XXXXXX-XXXXXX`, from `gcloud billing accounts list` or **Billing** in the console |
| `people` | none | emails that may open the app |
| `app_version` | none | a released version, `X.Y.Z` |
| `monthly_budget` | none | whole units of the billing account's currency |
| `oauth_client_id`, `oauth_client_secret` | none | the Web client of step 4 |
| `programmatic_clients` | `[]` | client ids whose ID tokens are accepted |
| `region` | `europe-west1` | |
| `image` | `null` | `null` means the released image of `app_version`. Any other image runs without the setup job |
| `demo_data` | `false` | `true` loads made-up data when the database has none |
| `database_protected` | `true` | `false` lets Terraform delete a database and its data, on `destroy` or when its name leaves `databases` |
| `databases` | `["moneyflow"]` | every database Terraform looks after |
| `database` | `"moneyflow"` | the live one, from `databases`: the app, the setup job, the backups and the rights use it |
| `bank_tokens` | `[]` | names of the bank tokens, as the accounts name them (`token_env`). Letters, digits and `_`, not `TZ` and not starting with `MONEYFLOW_`. Never a token itself |
| `bank_load` | `false` | `true` makes the bank job and the button. Needs `bank_tokens`, and a value in every secret |
| `bank_schedule` | `null` | when to load, as a cron line in `time_zone`, for example `"0 7 * * *"` |
| `bank_database` | `null` | the database from `databases` that the bank is loaded into. `null` means `database` |
| `backup_days` | `30` | how long a daily backup is kept, 1 to 98 |
| `time_zone` | `"Europe/Kyiv"` | `TZ` of the service and the jobs, which decides what day it is. Also the time zone of `bank_schedule` |
| `checker_repository` | `null` | `owner/repo` on GitHub, as GitHub writes it, that may check the backups |
| `min_instances`, `max_instances` | `0`, `1` | |

Outputs: `url`, `project_number`, `setup_job`, `checker_provider`, `checker_account`. The last two
are `null` without `checker_repository`.

The [example root](example/main.tf) passes on every input except `region` and the two
instance counts. Add those to its module call if you need them.

**Keep the Terraform state, and keep it private.** In the example it is the file
`terraform.tfstate` next to `main.tf`. Without it Terraform can't update or remove what it made.
It holds the OAuth client secret, so never commit it or `terraform.tfvars`.

## Apply

Get the code:

```sh
git clone https://github.com/freddiemcheart/moneyflow.git
cd moneyflow
git checkout vX.Y.Z # the release you put in app_version
cd deploy/gcp/example
```

There, write `terraform.tfvars`:

```hcl
project_id          = "your-project-id"
billing_account     = "XXXXXX-XXXXXX-XXXXXX"
people              = ["you@example.com"]
app_version         = "X.Y.Z" # a released version
monthly_budget      = 10 # in the billing account's currency
oauth_client_id     = "1234-abc.apps.googleusercontent.com"
oauth_client_secret = "..."
demo_data           = true # leave out to start with an empty database
```

Then:

```sh
gcloud auth application-default login
terraform init
terraform apply
```

The apply runs the setup job and waits for it. The service is updated only after the job.

- The first apply takes long: the indexes took 20 to 24 minutes on an empty database
  (measured twice, 2026-12-25 and 2026-12-27)
- On a new database, rights take a few minutes to work. The job waits up to 5 minutes for
  them
- If the setup job fails, the apply fails and the service is not updated. Read the job's log
  in **Cloud Run > Jobs**, then apply again: the job is made and run again

A newly enabled API can take a few minutes to answer. If the first apply says an API is not
enabled, wait and apply again. Open `url` and sign in with an account from `people`. Any other
account gets Google's refusal page.

Taking `demo_data` out later removes nothing. To start with an empty database, add a new name to
`databases`, set `database` to it, take `demo_data` out and apply. Then
[delete the old one](#delete-a-database).

## People

A person needs two things: an address in `people`, which opens the door at Google, and a role in the
app. An **Owner** can do everything, an **Editor** everything except the **People** page. What the
roles are: [Who can do what](../../docs/living-with-it.md#who-can-do-what).

While nobody has the owner role, the first address in `people` is the owner. So put yourself first
on a new installation.

### Add a person

1. Look at **People** in the app. If the person was here before, the old role is still stored and
   works again at once. Close it first if you don't want that
2. Add the address to `people`
3. In **Google Auth Platform > Audience**, add the address as a test user
4. `terraform apply`
5. The person signs in and waits for a role. An owner gives it on **People**

### Take a person out

1. Close the access on **People**. From the next request the person gets no data. This needs no apply
2. If the person is an owner, check that another owner stays and is in `people`
3. Take the address out of `people` and run `terraform apply`. The plan deletes the address's
   `google_iap_web_cloud_run_service_iam_member` and changes the service. Stop if it deletes
   anything else
4. Take the address out of the test users

### The owner can't get in

Give the role from your own computer. It works from the next request on. From the top of the
repository, with the id from the first command in place of `UID`:

```sh
gcloud auth login
gcloud firestore databases describe --project=PROJECT_ID --database=NAME --format="value(uid)"
export MONEYFLOW_DATABASE_URL="mongodb://UID.europe-west1.firestore.goog:443/NAME?loadBalanced=true&tls=true&retryWrites=false&authMechanism=MONGODB-OIDC"
uv run python -m moneyflow access list --db "$MONEYFLOW_DATABASE_URL"
uv run python -m moneyflow access set you@example.com owner --db "$MONEYFLOW_DATABASE_URL"
```

`NAME` is the live database, and `europe-west1` is your `region`. The address has to be in `people`
too, or Google refuses it before the app is asked.

## Move to a new version

- The module and `app_version` go to the same release. In the example, run `git fetch --tags` and
  `git checkout vX.Y.Z`, then change `app_version`. In a root of your own, change the `ref=` of the
  module and `app_version`
- Run `terraform init`, then `terraform apply`
- The setup job runs before the service is updated

## Go back

- Do the same with the older version
- The database stays as it is, because `migrate` only adds
- A release without the `databases` input knows the database by another address. Before the
  apply, from your root: `terraform state mv 'module.moneyflow.google_firestore_database.this["moneyflow"]' module.moneyflow.google_firestore_database.this`.
  It works only while the live database is `moneyflow`
- Such a release also has no backups, log filter or checker, so the apply removes them. Daily
  backups stop, and the request log with search text is kept again. Take the newer inputs out of
  your module call too, or Terraform refuses them
- A release without the bank inputs removes the bank job, the schedule and the secrets **with
  the tokens in them**. Take `bank_tokens`, `bank_load`, `bank_schedule` and `bank_database` out
  of your module call too
- The oldest version to go back to is the first release with this setup job

## Load the bank

The job `moneyflow-bank` runs `bank-load` with the same image as the app. It needs a token of the
bank for every name your accounts use. Do these in order.

1. Set `bank_tokens` to those names and apply. This makes the empty secrets and the rights
2. Put each token in by hand, in Google's console: **Security > Secret Manager**, the secret,
   **New version**. Paste the token. A line end after it isn't needed
3. Every secret needs a value first. Then set `bank_load = true` and apply
4. Press the button that loads the bank in the app, and check the result there
5. Set `bank_schedule` and apply

```hcl
bank_tokens   = ["MONOBANK_TOKEN"] # the names your accounts use
bank_load     = true
bank_schedule = "0 7 * * *"
```

`bank_schedule` does nothing without `bank_load`, or while `bank_database` names another database.

### Tokens

- To replace a token, add a new version to its secret. The next run takes it, with no apply
- Never switch a bad version off. The job takes the newest version even when it is switched
  off, so add the right token as a new version
- To add a name while `bank_load` is `true`: the apply makes the secret and fails on the job,
  because the secret is still empty. Put the token in and apply again: only the job is made
  again. Don't do it in the same apply as a new `app_version`, or the app waits too
- Taking a name out of `bank_tokens` deletes its secret, **with the token in it**
- Who read a token is in the audit log of Secret Manager, with the account and the secret's
  name. Look in **Logging > Logs Explorer**, at the data access logs. The Owner of the project
  can read the secrets

### Load a clone first

This needs `bank_tokens` with a value in each secret, and `bank_load = true`. To try the load
without writing to the live database, make a clone of it and
[take it into Terraform](#take-the-new-database-in), so its name is in `databases`. Leave out the
last step there, which makes it live. Then set `bank_database = "NEW_NAME"`. The job writes to the
clone only, and there is no button and no schedule. Start it in **Cloud Run > Jobs**. To go on
with the live database, remove `bank_database` and apply.

### What the job logs

One JSON line for each step: its number, its kind (`statement`, `balances` or `save`), the HTTP
code and the milliseconds. At the end, the counts. No id, name, amount, description or address.
A failed run ends with the reason instead: `token_refused` when the bank refuses a token,
`bank_down` when it doesn't answer. Both lines have `status`, the HTTP code of the bank's last
answer, or null when none came. A second run at the same time stops with `load_going`.
One exception: a run that failed with `row_refused` also logs the ids of the refused
transactions, so that you know which rows to answer.

## Watch the bank load

A schedule that never fires leaves no failed run, so the check runs outside the project.
[check-bank-load.sh](check-bank-load.sh) takes the project and the region. It needs `gcloud` and
`jq`. From the top of the repository:

```sh
deploy/gcp/check-bank-load.sh PROJECT_ID europe-west1
```

It exits 1 when the newest successful run of `moneyflow-bank` is older than `MAX_AGE_HOURS` (36).
With one load a day, one bad morning is quiet and the second one fails the check.

To run it every day, add it after the morning load to the workflow that
[watches the backups](#watch-the-backups). With `checker_repository` and `bank_load`, the
checker's account may list the runs of every job in the project. It sees how they ended, who
started them and their settings (the address of the database, the names of the secrets), never
the value of a secret. The role for this is made with `checker_repository` alone and given with
`bank_load`, because Google keeps a deleted role id reserved for weeks.

## Backups and restore

A restore never writes over a database. It makes a new one, which stands next to the old one
until you change `database`. Run `gcloud` with your own sign-in (`gcloud auth login`), and
`terraform` in your root. Changes made in the app after the point you restore from are not in
the new database.

### From a scheduled backup

```sh
gcloud firestore backups list --project=PROJECT_ID --location=europe-west1 \
  --format="table(name, database, state, snapshotTime)"
gcloud firestore databases restore --project=PROJECT_ID \
  --source-backup=projects/PROJECT_ID/locations/europe-west1/backups/BACKUP_ID \
  --destination-database=NEW_NAME
```

Take a backup whose state is `READY`. Then [take the new database in](#take-the-new-database-in).

### From the 7 days of history

Good for a wrong edit: pick a whole minute before it, in UTC. `LIVE_NAME` is the value of
`database`: after an earlier restore it isn't `moneyflow`, and the old one still answers.

```sh
gcloud firestore databases clone --project=PROJECT_ID \
  --source-database=projects/PROJECT_ID/databases/LIVE_NAME \
  --snapshot-time=YYYY-MM-DDTHH:MM:00Z \
  --destination-database=NEW_NAME
```

Then [take the new database in](#take-the-new-database-in).

### From a save-copy file

The file and its passphrase are all it needs, see
[Back up and restore](../../docs/living-with-it.md#back-up-and-restore). It also loads into a database on your own computer, with
no cloud at all.

1. Add `NEW_NAME` to `databases` and apply. This makes an empty database. In a new project,
   apply the module without `demo_data` and use its database: a file loads only into an empty one
2. Get its id:

   ```sh
   gcloud firestore databases describe --project=PROJECT_ID --database=NEW_NAME --format="value(uid)"
   ```

3. From the top of the repository, create the indexes and load the file. `--live` makes the
   database accept changes:

   ```sh
   export MONEYFLOW_DATABASE_URL="mongodb://UID.europe-west1.firestore.goog:443/NEW_NAME?loadBalanced=true&tls=true&retryWrites=false&authMechanism=MONGODB-OIDC"
   export MONEYFLOW_COPY_PASSPHRASE="<the passphrase of the file>"
   uv run python -m moneyflow migrate --db "$MONEYFLOW_DATABASE_URL"
   uv run python -m moneyflow load-copy FILE --live --db "$MONEYFLOW_DATABASE_URL"
   ```

4. Set `database = "NEW_NAME"` and apply, see [what happens then](#switch-the-live-database)

### Take the new database in

For a database made by `restore` or `clone`:

1. Add `NEW_NAME` to `databases`, keeping the old name
2. Import it, with the name of your module block in place of `moneyflow` after `module.`:

   ```sh
   terraform import 'module.moneyflow.google_firestore_database.this["NEW_NAME"]' projects/PROJECT_ID/databases/NEW_NAME
   ```

3. Apply. The plan may change the new database in place. Stop if it wants to replace or destroy
   a database
4. To compare it with a save-copy file, get the id and set the two variables as in
   [From a save-copy file](#from-a-save-copy-file), then:

   ```sh
   uv run python -m moneyflow load-copy FILE --check --db "$MONEYFLOW_DATABASE_URL"
   ```

5. Set `database = "NEW_NAME"` and apply

### Switch the live database

Changing `database` moves the rights, the backup schedule, the setup job and the service. The
bank job's right moves too.

- The app doesn't work during this apply: its rights move first, the service last
- If the setup job fails, the app stays down. Apply again, or set `database` back and apply
- Backups of the old database stay until they expire
- Change the name in the workflow that [watches the backups](#watch-the-backups)
- Don't switch during a bank load, or take `bank_schedule` out first. A load that starts in the
  middle of the apply fails, and the next one catches up

## Delete a database

Terraform never deletes a protected database, so do it by hand. It can't be the live one.

1. Take its name out of `databases` and apply. Terraform forgets it and leaves it in the project
2. Then:

   ```sh
   gcloud firestore databases update --project=PROJECT_ID --database=NAME --no-delete-protection
   gcloud firestore databases delete --project=PROJECT_ID --database=NAME
   ```

## Watch the backups

GCP sends nothing when a scheduled backup is missed, so the check runs outside the project.
[check-backup.sh](check-backup.sh) takes the project and the live database. It needs `gcloud` and
`jq`. From the top of the repository:

```sh
deploy/gcp/check-backup.sh PROJECT_ID moneyflow
```

It prints one `ok:` line and exits 0. It exits 1 with the reason when billing is off, when the
newest ready backup is older than `MAX_AGE_HOURS` (48), or when it can't read either of the two.
A new schedule has no backup on its first day, so it fails until there is one.

To run it every day from GitHub:

1. Set `checker_repository` to your repository and apply
2. In that repository, add a scheduled workflow on `main` with the permissions
   `id-token: write` and `contents: read`. It signs in with `google-github-actions/auth`, giving
   `checker_provider` as `workload_identity_provider` and `checker_account` as
   `service_account`, installs the Cloud CLI and runs the script
3. Make it fail once on purpose, with `MAX_AGE_HOURS=0`, to see that the email reaches you

No key is stored anywhere. The account can list backups and read the project, not a document.
Every workflow that runs on `main` can use it, also one started by `pull_request_target`.

## Remove it

`terraform destroy` removes the service, the job, the access list, the repository, the
service accounts, the budget, the log filter, the backup schedule and the checker. It also
removes the bank job, its schedule and the secrets **with the tokens in them**. Backups
already made stay, and are billed, until they expire. With `database_protected = true` every
database and its data stay in the project, and Terraform forgets them: a later apply stops
because the database exists, until you import it as in
[Take the new database in](#take-the-new-database-in). To delete the databases too, do it in this
order: set `database_protected = false`, apply, then destroy. The APIs stay on, and the project, the consent screen and the OAuth clients stay too.
GCP keeps the name of a deleted sign-in pool or custom role reserved for some weeks, so the
checker can't be made again right away. Deleting the project in the console removes everything
in it.

## Not proven yet

- The bank job has run in a real project with a made-up token only. A load with a real token, its
  schedule and the start from the app have not been tried there
- Loading a clone has not been tried
- A restore and a clone of this database have not been tried
