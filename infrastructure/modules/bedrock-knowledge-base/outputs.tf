output "knowledge_base_id" {
  description = "Knowledge base ID (for Retrieve / StartIngestionJob)."
  value       = aws_bedrockagent_knowledge_base.this.id
}

output "knowledge_base_arn" {
  description = "Knowledge base ARN (for IAM bedrock:Retrieve grants)."
  value       = aws_bedrockagent_knowledge_base.this.arn
}

output "data_source_id" {
  description = "S3 data source ID (for StartIngestionJob)."
  value       = aws_bedrockagent_data_source.s3.data_source_id
}
