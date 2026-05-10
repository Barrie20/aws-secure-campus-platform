#!/bin/bash
# Automated Backup Script for Campus Platform
# Runs daily via cron: 0 2 * * * /opt/campus/scripts/backup/automated-backup.sh
# Author: Alpha Yerroh Barrie

set -euo pipefail

ENVIRONMENT="${ENVIRONMENT:-dev}"
PROJECT="campus-platform"
TIMESTAMP=$(date +%Y%m%d-%H%M%S)
BACKUP_BUCKET="s3://${PROJECT}-${ENVIRONMENT}-backups"
RETENTION_DAYS=30
LOG_FILE="/var/log/campus/backup-${TIMESTAMP}.log"

log() {
    echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] $1" | tee -a "$LOG_FILE"
}

# 1. RDS Snapshot
backup_database() {
    log "Starting RDS snapshot..."

    local db_identifier="${PROJECT}-${ENVIRONMENT}-postgres"
    local snapshot_id="${db_identifier}-${TIMESTAMP}"

    aws rds create-db-snapshot \
        --db-instance-identifier "$db_identifier" \
        --db-snapshot-identifier "$snapshot_id" \
        --tags Key=Environment,Value=$ENVIRONMENT Key=Retention,Value=${RETENTION_DAYS}days

    # Wait for snapshot to complete
    aws rds wait db-snapshot-available \
        --db-snapshot-identifier "$snapshot_id"

    log "RDS snapshot completed: $snapshot_id"
}

# 2. Export Kubernetes configs
backup_kubernetes() {
    log "Backing up Kubernetes resources..."

    local k8s_backup_dir="/tmp/k8s-backup-${TIMESTAMP}"
    mkdir -p "$k8s_backup_dir"

    # Export all campus namespace resources
    for resource in deployments services configmaps secrets ingress networkpolicies; do
        kubectl get "$resource" -n campus -o yaml > "${k8s_backup_dir}/${resource}.yaml" 2>/dev/null || true
    done

    # Compress and upload
    tar -czf "/tmp/k8s-backup-${TIMESTAMP}.tar.gz" -C /tmp "k8s-backup-${TIMESTAMP}"
    aws s3 cp "/tmp/k8s-backup-${TIMESTAMP}.tar.gz" "${BACKUP_BUCKET}/kubernetes/${TIMESTAMP}/"

    log "Kubernetes backup uploaded to S3"
    rm -rf "$k8s_backup_dir" "/tmp/k8s-backup-${TIMESTAMP}.tar.gz"
}

# 3. Backup Terraform state
backup_terraform_state() {
    log "Backing up Terraform state..."

    aws s3 cp \
        "s3://${PROJECT}-tfstate/infrastructure/terraform.tfstate" \
        "${BACKUP_BUCKET}/terraform-state/${TIMESTAMP}/terraform.tfstate"

    log "Terraform state backed up"
}

# 4. Cleanup old backups
cleanup_old_backups() {
    log "Cleaning up backups older than ${RETENTION_DAYS} days..."

    # Delete old S3 objects
    aws s3 ls "${BACKUP_BUCKET}/kubernetes/" | while read -r line; do
        backup_date=$(echo "$line" | awk '{print $1}')
        if [[ $(date -d "$backup_date" +%s) -lt $(date -d "-${RETENTION_DAYS} days" +%s) ]]; then
            folder=$(echo "$line" | awk '{print $2}')
            aws s3 rm "${BACKUP_BUCKET}/kubernetes/${folder}" --recursive
            log "Deleted old backup: ${folder}"
        fi
    done

    # Delete old RDS snapshots
    aws rds describe-db-snapshots \
        --db-instance-identifier "${PROJECT}-${ENVIRONMENT}-postgres" \
        --query "DBSnapshots[?SnapshotCreateTime<='$(date -u -d "-${RETENTION_DAYS} days" +%Y-%m-%dT%H:%M:%S)'].DBSnapshotIdentifier" \
        --output text | tr '\t' '\n' | while read -r snapshot; do
        if [ -n "$snapshot" ]; then
            aws rds delete-db-snapshot --db-snapshot-identifier "$snapshot"
            log "Deleted old snapshot: $snapshot"
        fi
    done
}

# 5. Verify backup integrity
verify_backup() {
    log "Verifying backup integrity..."

    # Check RDS snapshot exists
    local latest_snapshot=$(aws rds describe-db-snapshots \
        --db-instance-identifier "${PROJECT}-${ENVIRONMENT}-postgres" \
        --query 'DBSnapshots | sort_by(@, &SnapshotCreateTime) | [-1].DBSnapshotIdentifier' \
        --output text)

    if [ "$latest_snapshot" == "None" ]; then
        log "ERROR: No RDS snapshot found!"
        exit 1
    fi

    # Check S3 backup exists
    if ! aws s3 ls "${BACKUP_BUCKET}/kubernetes/${TIMESTAMP}/" > /dev/null 2>&1; then
        log "ERROR: Kubernetes backup not found in S3!"
        exit 1
    fi

    log "Backup verification passed"
}

main() {
    log "=== BACKUP STARTED ==="

    backup_database
    backup_kubernetes
    backup_terraform_state
    cleanup_old_backups
    verify_backup

    log "=== BACKUP COMPLETED SUCCESSFULLY ==="
}

main
