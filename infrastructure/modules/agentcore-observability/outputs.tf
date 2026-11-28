output "trace_segment_destination" {
  description = "Where X-Ray trace segments are sent (CloudWatchLogs = Transaction Search enabled)."
  value       = aws_xray_trace_segment_destination.this.destination
}
