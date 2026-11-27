#!/bin/bash

# Set CF_API_TOKEN in the environment before running this script.
: "${CF_API_TOKEN:?Set CF_API_TOKEN in the environment before running this script}"
CF_BASE_URL="https://api.cloudflare.com/client/v4"
ZONE_ID="af5cc101580edba571558fae47397d75"

# Create audit log directory if it doesn't exist
mkdir -p /opt/stacks/data/audit

# Get current timestamp for audit trail
TIMESTAMP=$(date +"%Y-%m-%d_%H-%M-%S")

# Save current DNS records for audit
echo "Saving current DNS records for audit..."
curl -s -X GET "$CF_BASE_URL/zones/$ZONE_ID/dns_records" \
  -H "Authorization: Bearer $CF_API_TOKEN" \
  -H "Content-Type: application/json" \
  > "/opt/stacks/data/audit/dns_records_before_deletion_$TIMESTAMP.json"

echo "Current DNS records saved to /opt/stacks/data/audit/dns_records_before_deletion_$TIMESTAMP.json"

# Define records to delete (all records for predix.club domain)
# These are the records we identified as belonging to Predix:
RECORDS_TO_DELETE=(
  "81dca22bc57f10f173264a251b8982d5"  # admin.predix.club A record
  "60a191376bb14fcb84efa7a6cb4a8be5"  # api.predix.club A record
  "e740ebf0b51aff9445fa43ce00fce5f7"  # bet.predix.club A record
  "9898a5e2412943c7f856240edd9820f5"  # mail.predix.club A record
  "9c0add9b3b9aa195441180740ee3a386"  # partner.predix.club A record
  "1535433f19f055dec95119c92f274527"  # predix.club A record
  "fa64cfc6f7cd66d5407c24878e5d2eac"  # wallet.predix.club A record
  "464791b5e13519a4ed108f47b93ab3e9"  # predix.club MX record
  "ec22480c6ffaf0141e3ae79b7e8645f1"  # _dmarc.predix.club TXT record
  "82f729d5e84b992145e43e90ad92d586"  # mail._domainkey.predix.club TXT record
  "3dfcbc7576785857a0d7cf9788f4e9b4"  # predix.club TXT record (SPF)
)

# Log the records we're about to delete
echo "Records to be deleted:" > "/opt/stacks/data/audit/deleted_records_$TIMESTAMP.txt"
for record_id in "${RECORDS_TO_DELETE[@]}"; do
  echo "$record_id" >> "/opt/stacks/data/audit/deleted_records_$TIMESTAMP.txt"
done

echo "Deleting Predix DNS records..."
for record_id in "${RECORDS_TO_DELETE[@]}"; do
  echo "Deleting record ID: $record_id"
  DELETE_RESPONSE=$(curl -s -X DELETE "$CF_BASE_URL/zones/$ZONE_ID/dns_records/$record_id" \
    -H "Authorization: Bearer $CF_API_TOKEN" \
    -H "Content-Type: application/json")

  SUCCESS=$(echo "$DELETE_RESPONSE" | jq -r '.success')
  if [ "$SUCCESS" = "true" ]; then
    echo "  Successfully deleted record ID: $record_id"
  else
    echo "  Failed to delete record ID: $record_id"
    echo "  Error: $(echo "$DELETE_RESPONSE" | jq -r '.errors')"
  fi
done

echo "Deletion process completed."

# Save the list of deleted records to the audit file
echo "Deleted record IDs:" > "/opt/stacks/data/85-predix-decommission-audit.md"
echo "" >> "/opt/stacks/data/85-predix-decommission-audit.md"
for record_id in "${RECORDS_TO_DELETE[@]}"; do
  echo "- $record_id" >> "/opt/stacks/data/85-predix-decommission-audit.md"
done

echo "Audit information saved to /opt/stacks/data/85-predix-decommission-audit.md"

# Verify remaining DNS records
echo ""
echo "Verifying remaining DNS records..."
curl -s -X GET "$CF_BASE_URL/zones/$ZONE_ID/dns_records" \
  -H "Authorization: Bearer $CF_API_TOKEN" \
  -H "Content-Type: application/json" \
  > "/opt/stacks/data/audit/dns_records_after_deletion_$TIMESTAMP.json"

echo "Remaining DNS records saved to /opt/stacks/data/audit/dns_records_after_deletion_$TIMESTAMP.json"

# Display remaining records
echo ""
echo "Remaining DNS records:"
curl -s -X GET "$CF_BASE_URL/zones/$ZONE_ID/dns_records" \
  -H "Authorization: Bearer $CF_API_TOKEN" \
  -H "Content-Type: application/json" | jq '.result[] | {id: .id, name: .name, type: .type, content: .content}'