variable "region" {
  description = "Where the server stands. ap-south-1 is Mumbai."
  type        = string
  default     = "ap-south-1"
}

variable "instance_type" {
  description = "Size of the server. All of these have at least 4 GB of memory and cost about 0.03 to 0.10 dollars an hour in Mumbai."
  type        = string
  default     = "c7i-flex.large"

  # A typing mistake must not start a big and expensive server.
  validation {
    condition     = contains(["t3a.medium", "t3.medium", "c7i-flex.large", "m7i-flex.large"], var.instance_type)
    error_message = "Use t3a.medium, t3.medium, c7i-flex.large or m7i-flex.large."
  }
}

variable "hours" {
  description = "After this time, the server deletes itself."
  type        = number
  default     = 4

  validation {
    condition     = var.hours >= 1 && var.hours <= 8 && floor(var.hours) == var.hours
    error_message = "Use a whole number from 1 to 8."
  }
}

variable "revision" {
  description = "Which version of our code the server gets: the full commit ID."
  type        = string

  validation {
    condition     = can(regex("^[0-9a-f]{40}$", var.revision))
    error_message = "Use the full commit ID, with 40 characters."
  }
}
