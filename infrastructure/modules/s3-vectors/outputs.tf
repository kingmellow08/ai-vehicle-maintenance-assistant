output "vector_bucket_name" {
  description = "Vector bucket name."
  value       = aws_s3vectors_vector_bucket.this.vector_bucket_name
}

output "vector_bucket_arn" {
  description = "Vector bucket ARN."
  value       = aws_s3vectors_vector_bucket.this.vector_bucket_arn
}

output "index_arns" {
  description = "Map of index name => index ARN."
  value       = { for k, i in aws_s3vectors_index.this : k => i.index_arn }
}
