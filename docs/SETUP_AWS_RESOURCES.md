# AWS Resources Setup Guide

Three resources must be created **once** in the AWS console before the first
Terraform run. Terraform then references them as read-only data sources.

## Overview

| # | Resource | Why manually? | Default name |
|---|----------|---------------|--------------|
| 1 | S3 bucket | Terraform state bootstrap (chicken-and-egg) | `bt-aqi-tfstate` |
| 2 | ECR repository | Container registry created once, images pushed to it | `bt-aqi-lambda` |
| 3 | IAM role + OIDC provider | GitHub Actions assumes this role to run `terraform apply` — must exist before the first deploy | `bt-aqi-github-deploy` |

All resources are in `eu-central-1` (or your chosen region).

---

## 1. S3 bucket for Terraform state

**Console path:** S3 → Create bucket

| Setting | Value |
|---------|-------|
| Bucket name | `bt-aqi-tfstate` |
| Region | `eu-central-1` (or your region) |
| Object ownership | ACLs disabled (recommended) |
| Block all public access | On (recommended) |
| Versioning | **Enable** |
| Default encryption | SSE-S3 (AES-256) |

No bucket policy needed. Terraform uses S3 native state locking
(`use_lockfile = true`, Terraform 1.10+) — no separate DynamoDB lock table
required.

---

## 2. ECR repository for the Lambda container image

**Console path:** ECR → Create repository

| Setting | Value |
|---------|-------|
| Visibility | Private |
| Repository name | `bt-aqi-lambda` |
| Tag immutability | Mutable |
| Scan on push | Enable |

After creating it, note the repository URI (shown in the ECR console). Put it in
a GitHub secret called `ECR_REPOSITORY_URL`:

```
<account-id>.dkr.ecr.eu-central-1.amazonaws.com/bt-aqi-lambda
```

---

## 3. IAM OIDC identity provider + deploy role

This is the role GitHub Actions assumes via OIDC (no long-lived access keys).
Terraform references it as a data source by name — it must exist before the
first deploy.

### 3a. Create the OIDC identity provider

**Console path:** IAM → Identity providers → Add provider

| Setting | Value |
|---------|-------|
| Provider type | OpenID Connect |
| Provider URL | `https://token.actions.githubusercontent.com` |
| Audience | `sts.amazonaws.com` |

> **Important:** AWS may auto-populate the thumbprint. As of 2023, GitHub's
> OIDC token uses a root CA that AWS manages automatically — accept the default
> thumbprint AWS shows.

### 3b. Create the IAM role

**Console path:** IAM → Roles → Create role

**Step 1 — Trusted entity:**
- Select "Web identity"
- Identity provider: the one you just created
- Audience: `sts.amazonaws.com`

**Step 2 — Permissions (attach inline policy):**

Create an inline policy with these permissions. This grants everything the
deploy workflow needs (Terraform apply + Lambda update + S3 sync + CloudFront
invalidation):

```json
{
	"Version": "2012-10-17",
	"Statement": [
		{
			"Sid": "TerraformInfra",
			"Effect": "Allow",
			"Action": [
				"s3:*",
				"dynamodb:*",
				"lambda:*",
				"kms:Decrypt",
				"kms:DescribeKey",
				"kms:CancelKeyDeletion",
				"kms:EnableKey",
				"kms:DisableKey",
				"kms:ScheduleKeyDeletion",
				"kms:PutKeyPolicy",
				"kms:GetKeyPolicy",
				"kms:CreateGrant",
				"kms:ListGrants",
				"kms:CreateKey",
				"iam:CreateRole",
				"iam:DeleteRole",
				"iam:GetRole",
				"iam:TagRole",
				"iam:ListRoleTags",
				"iam:AttachRolePolicy",
				"iam:DetachRolePolicy",
				"iam:PutRolePolicy",
				"iam:DeleteRolePolicy",
				"iam:GetRolePolicy",
				"iam:ListRolePolicies",
				"iam:ListAttachedRolePolicies",
				"iam:ListInstanceProfilesForRole",
				"apigateway:*",
				"cloudfront:*",
				"logs:*",
				"ecr:GetAuthorizationToken",
				"ecr:BatchCheckLayerAvailability",
				"ecr:GetDownloadUrlForLayer",
				"ecr:BatchGetImage",
				"ecr:InitiateLayerUpload",
				"ecr:UploadLayerPart",
				"ecr:CompleteLayerUpload",
				"ecr:PutImage",
				"ecr:DescribeImages",
				"ecr:DescribeRepositories",
				"ecr:GetRepositoryPolicy",
				"ecr:ListTagsForResource"
			],
			"Resource": "*"
		},
		{
			"Sid": "PassLambdaRole",
			"Effect": "Allow",
			"Action": "iam:PassRole",
			"Resource": "arn:aws:iam::602689946870:role/bt-aqi-lambda-role",
			"Condition": {
				"StringEquals": {
					"iam:PassedToService": "lambda.amazonaws.com"
				}
			}
		}
	]
}
```

**Step 3 — Trust policy (edit after creation):**

After creating the role, edit the trust policy to scope it to your repo's
`main` branch only. Replace `YOUR_GITHUB_ORG` and `YOUR_REPO` with your actual
GitHub owner and repo name:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": {
        "Federated": "arn:aws:iam::602689946870:oidc-provider/token.actions.githubusercontent.com"
      },
      "Action": "sts:AssumeRoleWithWebIdentity",
      "Condition": {
        "StringEquals": {
          "token.actions.githubusercontent.com:aud": "sts.amazonaws.com"
        },
        "StringLike": {
          "token.actions.githubusercontent.com:sub": "repo:bt4it@195440988/25-09-Bt-AirQualityIndex@1314168545:environment:production"
        }
      }
    }
  ]
}
```

> **Why the `@` format?** As of 2025, GitHub's OIDC tokens include numeric
> entity IDs in the `sub` claim — e.g. `repo:bt4it@195440988/25-09-Bt-AirQualityIndex@1314168545:environment:production`.
> The old `repo:org/repo:*` pattern no longer matches because the `@` breaks
> the expected `/`-separated path. Use `StringLike` with the full subject
> string (wildcards allowed). To also allow pushes without a named
> environment, add a second `sub` entry ending in `:ref:refs/heads/main`.

> Account ID `602689946870` is filled in for this project. If you copy this
> to another project, update it.

**Role name:** `bt-aqi-github-deploy`

After creating the role, note its ARN (shown on the role summary page).

---

## After creating all three

1. Run Terraform from your local machine (with your admin credentials):

   ```bash
   cd terraform
   terraform init -migrate-state
   terraform apply
   ```

   This creates the S3 frontend bucket, DynamoDB cache table, Lambda, API
   Gateway, CloudFront distribution, and Lambda IAM role + policies.

2. Note the outputs:

   ```bash
   terraform output github_deploy_role_arn
   terraform output lambda_function_name
   terraform output cloudfront_distribution_id
   ```

3. Add these GitHub secrets and variables:

   | Type | Name | Value |
   |------|------|-------|
   | Secret | `AWS_ROLE_TO_ASSUME` | The deploy role ARN (from step 3b above — not the Terraform output, since Terraform only reads it) |
   | Secret | `ECR_REPOSITORY_URL` | ECR repo URI (from step 2 above) |
   | Variable | `AWS_REGION` | `eu-central-1` |
   | Variable | `LAMBDA_FUNCTION_NAME` | `lambda_function_name` output |
   | Variable | `CLOUDFRONT_DISTRIBUTION_ID` | `cloudfront_distribution_id` output |
   | Variable | `FRONTEND_BUCKET_NAME` | `bt-aqi-frontend` |

4. Push to `main`. The deploy workflow will:
   - Assume the deploy role via OIDC (no access keys)
   - Build and push the Lambda image to ECR
   - Run `terraform apply`
   - Update the Lambda function code
   - Sync the frontend to S3
   - Invalidate the CloudFront cache
