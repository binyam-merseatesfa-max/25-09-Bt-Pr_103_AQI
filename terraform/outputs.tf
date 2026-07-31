output "frontend_bucket_name" {
  description = "S3 bucket hosting the static frontend"
  value       = aws_s3_bucket.frontend.id
}

output "api_gateway_invoke_url" {
  description = "API Gateway HTTP API invoke URL"
  value       = aws_apigatewayv2_stage.default.invoke_url
}

output "cloudfront_domain" {
  description = "CloudFront distribution domain (the public site URL)"
  value       = aws_cloudfront_distribution.cdn.domain_name
}

output "ecr_repository_url" {
  description = "ECR repo to push the Lambda image to (externally managed)"
  value       = data.aws_ecr_repository.lambda.repository_url
}

output "dynamodb_table_name" {
  description = "DynamoDB cache table (used in Phase 4)"
  value       = aws_dynamodb_table.cache.name
}

output "github_deploy_role_arn" {
  description = "IAM role ARN that GitHub Actions assumes via OIDC — put this in GitHub secret AWS_ROLE_TO_ASSUME"
  value       = data.aws_iam_role.github_deploy.arn
}

output "lambda_function_name" {
  description = "Lambda function name — used by the deploy workflow"
  value       = aws_lambda_function.api.function_name
}

output "cloudfront_distribution_id" {
  description = "CloudFront distribution ID — used for cache invalidation"
  value       = aws_cloudfront_distribution.cdn.id
}
