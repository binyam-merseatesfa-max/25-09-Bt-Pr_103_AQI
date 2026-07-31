# ---------------------------------------------------------------------------
# S3 bucket — static frontend (Phase 3) + Terraform state (optional)
# ---------------------------------------------------------------------------

resource "aws_s3_bucket" "frontend" {
  bucket = "${var.project_name}-frontend"
  # force_destroy so terraform destroy can delete the bucket even when it
  # contains synced frontend objects (otherwise destroy fails on a
  # non-empty bucket and you have to empty it manually first).
  force_destroy = true

  tags = {
    Name    = "${var.project_name}-frontend"
    Version = var.app_tag
  }
}

# Block all public access — CloudFront OAC is the only reader
resource "aws_s3_bucket_public_access_block" "frontend" {
  bucket                  = aws_s3_bucket.frontend.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# ---------------------------------------------------------------------------
# DynamoDB — cache + hit counter (schema from PROJECT_CHARTER)
# Phase 4 wires the Lambda to this table; we create it now so the IAM
# policy is ready.
# ---------------------------------------------------------------------------

resource "aws_dynamodb_table" "cache" {
  name         = "${var.project_name}-cache"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "city_id"

  attribute {
    name = "city_id"
    type = "S"
  }

  tags = {
    Name    = "${var.project_name}-cache"
    Version = var.app_tag
  }
}

# ---------------------------------------------------------------------------
# DynamoDB — city wishlist (Phase 5)
# Visitors suggest cities they'd like to see added; the most-requested ones
# form a leaderboard that feeds the future semi-automated onboarding.
# ---------------------------------------------------------------------------

resource "aws_dynamodb_table" "wishlist" {
  name         = "${var.project_name}-wishlist"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "city_name"

  attribute {
    name = "city_name"
    type = "S"
  }

  tags = {
    Name    = "${var.project_name}-wishlist"
    Version = var.app_tag
  }
}

# ---------------------------------------------------------------------------
# Externally-managed resources (created once in the AWS console — see
# docs/SETUP_AWS_RESOURCES.md). Terraform references them as data sources.
# ---------------------------------------------------------------------------

# ECR repository for the Lambda container image
data "aws_ecr_repository" "lambda" {
  name = var.ecr_repository_name
}

# IAM role that GitHub Actions assumes via OIDC — created manually so the
# first `terraform apply` (run by that very role) can succeed.
data "aws_iam_role" "github_deploy" {
  name = var.github_deploy_role_name
}

# ---------------------------------------------------------------------------
# IAM role for the Lambda function
# ---------------------------------------------------------------------------

data "aws_caller_identity" "current" {}

data "aws_iam_policy_document" "lambda_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "lambda" {
  name               = "${var.project_name}-lambda-role"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
  tags               = { Version = var.app_tag }
}

data "aws_iam_policy_document" "lambda_perms" {
  # CloudWatch Logs
  statement {
    actions = [
      "logs:CreateLogGroup",
      "logs:CreateLogStream",
      "logs:PutLogEvents",
    ]
    resources = ["*"]
  }

  # DynamoDB cache table
  statement {
    actions = [
      "dynamodb:GetItem",
      "dynamodb:PutItem",
      "dynamodb:UpdateItem",
    ]
    resources = [aws_dynamodb_table.cache.arn]
  }

  # DynamoDB wishlist table (Phase 5)
  statement {
    actions = [
      "dynamodb:PutItem",
      "dynamodb:UpdateItem",
      "dynamodb:Scan",
    ]
    resources = [aws_dynamodb_table.wishlist.arn]
  }

  # KMS: decrypt the function's own environment variables. A stale
  # customer-managed KMS key from a previous Terraform run may still be
  # attached to the function. Without kms:Decrypt the Lambda cannot boot.
  # Once kms_key_arn = "" takes effect and the key is cleared, this becomes
  # a harmless no-op since the default AWS-managed key needs no IAM grant.
  statement {
    actions   = ["kms:Decrypt"]
    resources = ["arn:aws:kms:${var.aws_region}:${data.aws_caller_identity.current.account_id}:key/*"]
  }

}

resource "aws_iam_role_policy" "lambda" {
  name   = "${var.project_name}-lambda-policy"
  role   = aws_iam_role.lambda.id
  policy = data.aws_iam_policy_document.lambda_perms.json
}

# ---------------------------------------------------------------------------
# Lambda — container image from ECR
# ---------------------------------------------------------------------------

resource "aws_lambda_function" "api" {
  function_name = "${var.project_name}-api"
  role          = aws_iam_role.lambda.arn
  package_type  = "Image"
  image_uri     = "${data.aws_ecr_repository.lambda.repository_url}:latest"
  timeout       = 30
  memory_size   = 512
  # Explicitly empty: use the default AWS-managed KMS key for env-var
  # encryption. Setting "" (vs omitting) makes Terraform actively clear any
  # stale customer-managed key on the next apply. Omitting the attribute
  # would leave whatever key was previously attached, which breaks
  # invocations if that key was scheduled for deletion.
  kms_key_arn = ""

  environment {
    variables = {
      DDB_TABLE_NAME      = aws_dynamodb_table.cache.name
      WISHLIST_TABLE_NAME  = aws_dynamodb_table.wishlist.name
    }
  }

  tags = {
    Name    = "${var.project_name}-api"
    Version = var.app_tag
  }

  # Ensure the image is pushed before create/update
  lifecycle {
    ignore_changes = [image_uri]
  }
}

# ---------------------------------------------------------------------------
# API Gateway — HTTP API (cheaper, simpler than REST API)
# ---------------------------------------------------------------------------

resource "aws_apigatewayv2_api" "http" {
  name          = "${var.project_name}-api"
  protocol_type = "HTTP"
  tags          = { Version = var.app_tag }
}

resource "aws_apigatewayv2_integration" "lambda" {
  api_id                 = aws_apigatewayv2_api.http.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.api.invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "proxy" {
  api_id    = aws_apigatewayv2_api.http.id
  route_key = "ANY /api/{proxy+}"
  target    = "integrations/${aws_apigatewayv2_integration.lambda.id}"
}

resource "aws_apigatewayv2_route" "root_api" {
  api_id    = aws_apigatewayv2_api.http.id
  route_key = "ANY /api"
  target    = "integrations/${aws_apigatewayv2_integration.lambda.id}"
}

resource "aws_lambda_permission" "apigw" {
  statement_id  = "AllowAPIGatewayInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.api.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.http.execution_arn}/*/*"
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.http.id
  name        = "$default"
  auto_deploy = true
  tags        = { Version = var.app_tag }
}

# ---------------------------------------------------------------------------
# CloudFront — serves S3 frontend, proxies /api/* to API Gateway
# ---------------------------------------------------------------------------

resource "aws_cloudfront_origin_access_control" "s3" {
  name                              = "${var.project_name}-s3-oac"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

resource "aws_cloudfront_distribution" "cdn" {
  enabled             = true
  is_ipv6_enabled     = true
  comment             = "${var.project_name} frontend + API proxy"
  price_class         = "PriceClass_100" # EU + NA
  default_root_object = "index.html"

  # S3 origin for static files
  origin {
    domain_name              = aws_s3_bucket.frontend.bucket_regional_domain_name
    origin_id                = "s3-frontend"
    origin_access_control_id = aws_cloudfront_origin_access_control.s3.id
  }

  # API Gateway origin for /api/*
  # No origin_path: API Gateway HTTP APIs use an auto-deployed $default stage
  # that intercepts all requests to the API endpoint, so the raw path
  # (/api/cities) reaches the route handler without a stage prefix.
  origin {
    domain_name = "${aws_apigatewayv2_api.http.id}.execute-api.${var.aws_region}.amazonaws.com"
    origin_id   = "api-gateway"
    custom_origin_config {
      http_port              = 80
      https_port             = 443
      origin_protocol_policy = "https-only"
      origin_ssl_protocols   = ["TLSv1.2"]
    }
  }

  # Default cache behavior -> S3
  default_cache_behavior {
    target_origin_id       = "s3-frontend"
    viewer_protocol_policy = "redirect-to-https"
    allowed_methods        = ["GET", "HEAD", "OPTIONS"]
    cached_methods         = ["GET", "HEAD"]
    forwarded_values {
      query_string = false
      cookies { forward = "none" }
    }
    min_ttl     = 0
    default_ttl = 300
    max_ttl     = 3600
  }

  # /api/* -> API Gateway (no caching)
  ordered_cache_behavior {
    path_pattern           = "/api/*"
    target_origin_id       = "api-gateway"
    viewer_protocol_policy = "redirect-to-https"
    allowed_methods        = ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]
    cached_methods         = ["GET", "HEAD"]
    forwarded_values {
      query_string = true
      headers      = ["Accept", "Content-Type"]
      cookies { forward = "all" }
    }
    min_ttl = 0
    max_ttl = 0
  }

  restrictions {
    geo_restriction { restriction_type = "none" }
  }

  viewer_certificate {
    cloudfront_default_certificate = true
  }

  tags = {
    Name    = "${var.project_name}-cdn"
    Version = var.app_tag
  }
}

# S3 bucket policy allowing CloudFront OAC to read objects
resource "aws_s3_bucket_policy" "frontend_cdn" {
  bucket = aws_s3_bucket.frontend.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "AllowCloudFrontServicePrincipal"
      Effect    = "Allow"
      Principal = { Service = "cloudfront.amazonaws.com" }
      Action    = "s3:GetObject"
      Resource  = "${aws_s3_bucket.frontend.arn}/*"
      Condition = {
        StringEquals = {
          "AWS:SourceArn" = aws_cloudfront_distribution.cdn.arn
        }
      }
    }]
  })
}
