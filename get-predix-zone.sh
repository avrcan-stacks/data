#!/bin/bash

# Set CF_API_TOKEN in the environment before running this script.
: "${CF_API_TOKEN:?Set CF_API_TOKEN in the environment before running this script}"
CF_BASE_URL="https://api.cloudflare.com/client/v4"

# Get zone ID for predix.club
echo "Getting zone ID for predix.club..."
ZONE_RESPONSE=$(curl -s -X GET "$CF_BASE_URL/zones?name=predix.club" \
  -H "Authorization: Bearer $CF_API_TOKEN" \
  -H "Content-Type: application/json")

echo "Zone response:"
echo "$ZONE_RESPONSE" | jq '.'

ZONE_ID=$(echo "$ZONE_RESPONSE" | jq -r '.result[0].id')
echo "Zone ID: $ZONE_ID"