#!/bin/bash

# Set CF_API_TOKEN in the environment before running this script.
: "${CF_API_TOKEN:?Set CF_API_TOKEN in the environment before running this script}"
CF_BASE_URL="https://api.cloudflare.com/client/v4"
ZONE_ID="af5cc101580edba571558fae47397d75"

# Get all DNS records for the zone
echo "Getting all DNS records for predix.club zone..."
RECORDS_RESPONSE=$(curl -s -X GET "$CF_BASE_URL/zones/$ZONE_ID/dns_records" \
  -H "Authorization: Bearer $CF_API_TOKEN" \
  -H "Content-Type: application/json")

echo "DNS Records:"
echo "$RECORDS_RESPONSE" | jq '.'