# MoneyFlow on Google Cloud

A Terraform module that puts MoneyFlow in your own Google Cloud project, open only to the
Google accounts you list.

**The list is not the only way in.** A grant of `roles/iap.httpsResourceAccessor` on the
project, folder or organization also lets an account in, and Terraform does not show it. To
list the grants at all these levels:

```sh
gcloud projects get-ancestors-iam-policy PROJECT_ID
```

## What it makes

- Turns on the APIs it needs. It never turns them off
- A Cloud Run service `moneyflow` (1 vCPU, 512 MiB, at most one instance)
- Identity-Aware Proxy in front of it: Google sign-in, only for `people`
- An Artifact Registry remote repository that pulls the image from ghcr.io
- A Firestore database `moneyflow` (Enterprise edition, MongoDB access on) in `region`
- A service account `moneyflow-app` for the service, with `roles/datastore.user` on that
  database only
- A Cloud Run job `moneyflow-setup` that creates the indexes, and the service account
  `moneyflow-setup` for it, with `roles/datastore.owner` on that database only
- A budget with email alerts

## What it costs

- **A budget only sends email.** It does not stop spending. Alerts go to the billing
  account's admins and users at 50, 90 and 100 percent of `monthly_budget`, and when the
  forecast reaches 100 percent. Credits are not subtracted
- Cloud Run has a free monthly amount (180,000 vCPU-seconds, 360,000 GiB-seconds,
  2 million requests). With `min_instances = 0` light use stays inside it
- `min_instances = 1` costs about 10 USD a month
- Artifact Registry: 0.5 GiB free, then about 0.10 USD per GiB a month
- The cap on instances can be passed for a short time
- Firestore has a free daily amount (1 GiB stored, 50,000 read units, 40,000 write units).
  After it, reads and writes are billed per unit
- The setup job runs once for each new version and uses the Cloud Run free amount

Prices change. Check Google's pricing pages.

## You need

- A Google account and Terraform 1.6 or newer
- The Google Cloud CLI to sign in, or Cloud Shell, which has both
- The Owner role on the project, and the right to make budgets on the billing account

## Before the first apply, in the console

Do these in order.

1. Create a project and link a billing account to it
2. In **APIs & Services > Library**, enable **Service Usage API** and **Cloud Resource
   Manager API**. Terraform needs them to turn on the others
3. In **Google Auth Platform > Branding**, set an app name and a support email. Under
   **Audience**, choose **External**, leave the status at **Testing** and add every person
   from `people` as a test user. Publishing also works, but Google asks for a public home
   page and a privacy policy first
4. Under **Clients**, create a client of type **Web application**. Copy its id and secret.
   Then edit it and add this authorised redirect URI, with the id in place of `CLIENT_ID`:
   `https://iap.googleapis.com/v1/oauth/clientIds/CLIENT_ID:handleRedirect`
5. Only if a phone app has to sign in: create a second client of type **iOS** with the
   app's bundle id, and put its id in `programmatic_clients`

Google does not let Terraform create these clients.

## Inputs

| Input | Default | |
|---|---|---|
| `project_id` | none | the project of step 1 |
| `billing_account` | none | `XXXXXX-XXXXXX-XXXXXX` |
| `people` | none | emails that may open the app |
| `app_version` | none | a released version, `X.Y.Z` |
| `monthly_budget` | none | whole units of the billing account's currency |
| `oauth_client_id`, `oauth_client_secret` | none | the Web client of step 4 |
| `programmatic_clients` | `[]` | client ids whose ID tokens are accepted |
| `region` | `europe-west1` | |
| `image` | `null` | `null` means the released image of `app_version`. Any other image runs without the setup job |
| `demo_data` | `false` | `true` loads made-up data when the database has none |
| `database_protected` | `true` | `false` lets `terraform destroy` delete the database and its data |
| `min_instances`, `max_instances` | `0`, `1` | |

Outputs: `url`, `project_number`, `setup_job`.

The [example root](example/main.tf) passes on every input except `region` and the two
instance counts. Add those to its module call if you need them.

**Keep the Terraform state private.** It holds the OAuth client secret. Never commit
`terraform.tfvars` or a state file.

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
monthly_budget      = 10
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

- The first apply takes long: the indexes took about 20 minutes on an empty database
  (measured once, 2026-12-25)
- On a new database, rights take a few minutes to work. The job waits up to 5 minutes for
  them
- If the setup job fails, the apply fails and the service is not updated. Read the job's log
  in **Cloud Run > Jobs**, then apply again: the job is made and run again

A newly enabled API can take a few minutes to answer. If the first apply says an API is not
enabled, wait and apply again. Open `url` and sign in with an account from `people`.

## Move to a new version

- The module and `app_version` go to the same release. In the example, run `git fetch --tags` and
  `git checkout vX.Y.Z`, then change `app_version`. In a root of your own, change the `ref=` of the
  module and `app_version`
- Run `terraform init`, then `terraform apply`
- The setup job runs before the service is updated

## Go back

- Do the same with the older version
- The database stays as it is, because `migrate` only adds
- The oldest version to go back to is the first release with this setup job

## Remove it

`terraform destroy` removes the service, the job, the access list, the repository, the
service accounts and the budget. With `database_protected = true` the database and its data
stay in the project, and Terraform forgets them: a later apply stops because the database
exists. To delete it too, set `database_protected = false`, apply, then destroy. The APIs
stay on, and the project, the consent screen and the OAuth clients stay too. Deleting the
project in the console removes everything in it.

## Not proven yet

- Cloud Run pulling the app's image through the `ghcr.io` repository has not been tried. The
  repository itself is created without errors
- The database, the two grants and the setup job have not been applied to a real project
- That a failed run of the setup job fails the apply has not been tried
