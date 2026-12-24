# MoneyFlow on Google Cloud

A Terraform module that puts MoneyFlow in your own Google Cloud project, open only to the
Google accounts you list.

**The list is not the only way in.** A grant of `roles/iap.httpsResourceAccessor` on the
project, folder or organization also lets an account in, and Terraform does not show it. To
list the grants at all these levels:

```sh
gcloud projects get-ancestors-iam-policy PROJECT_ID
```

**State today:** the module makes the address, the sign-in and the budget. It does not make
a database or give the app its settings yet, so the released image would not start. Set
`image = "us-docker.pkg.dev/cloudrun/container/hello"` (Google's public hello page) until then.

## What it makes

- Turns on the APIs it needs. It never turns them off
- A Cloud Run service `moneyflow` (1 vCPU, 512 MiB, at most one instance)
- Identity-Aware Proxy in front of it: Google sign-in, only for `people`
- An Artifact Registry remote repository that pulls the image from ghcr.io
- A service account `moneyflow-app` for the service, with no rights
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
   **Audience**, choose **External** and publish the app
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
| `image` | `null` | `null` means the released image of `app_version` |
| `min_instances`, `max_instances` | `0`, `1` | |

Outputs: `url`, `project_number`.

The [example root](example/main.tf) passes on every input except `region` and the two
instance counts. Add those to its module call if you need them.

**Keep the Terraform state private.** It holds the OAuth client secret. Never commit
`terraform.tfvars` or a state file.

## Apply

Get the code:

```sh
git clone https://github.com/freddiemcheart/moneyflow.git
cd moneyflow/deploy/gcp/example
```

There, write `terraform.tfvars`:

```hcl
project_id          = "your-project-id"
billing_account     = "XXXXXX-XXXXXX-XXXXXX"
people              = ["you@example.com"]
app_version         = "0.0.0" # not used while image is set
monthly_budget      = 10
oauth_client_id     = "1234-abc.apps.googleusercontent.com"
oauth_client_secret = "..."
image               = "us-docker.pkg.dev/cloudrun/container/hello"
```

Then:

```sh
gcloud auth application-default login
terraform init
terraform apply
```

A newly enabled API can take a few minutes to answer. If the first apply says an API is not
enabled, wait and apply again. Open `url` and sign in with an account from `people`.

## Remove it

`terraform destroy` removes the service, the access list, the repository, the service
account and the budget. The APIs stay on, and the project, the consent screen and the OAuth
clients stay too. Deleting the project in the console removes everything in it.

## Not proven yet

These are expectations that have not been tried:

- Artifact Registry takes `https://ghcr.io` as a remote repository and Cloud Run pulls
  from it
- A published External consent screen needs no review by Google for the plain sign-in. If
  Google asks for one, list the people as test users instead
- An ID token made for an iOS client gets through the proxy
