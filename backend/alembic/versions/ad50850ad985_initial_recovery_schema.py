"""initial recovery schema

Revision ID: ad50850ad985
Revises:
Create Date: 2026-12-23 15:30:49.986274

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'ad50850ad985'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('tenants',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('tenant_code', sa.String(length=80), nullable=False),
        sa.Column('display_name', sa.String(length=120), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('tenant_code')
    )
    op.create_table('brand_configs',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.Column('brand', sa.String(length=120), nullable=False),
        sa.Column('tone', sa.String(length=40), nullable=False),
        sa.Column('allowed_actions', postgresql.ARRAY(sa.String(length=40)), nullable=False),
        sa.Column('supported_languages', postgresql.ARRAY(sa.String(length=16)), nullable=False),
        sa.Column('reminder_delay_minutes', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint('reminder_delay_minutes >= 0', name='ck_brand_reminder'),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('tenant_id', 'brand', name='uq_brand_per_tenant')
    )
    op.create_table('shipments',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.Column('awb', sa.String(length=100), nullable=False),
        sa.Column('brand', sa.String(length=120), nullable=False),
        sa.Column('payment_mode', sa.String(length=16), nullable=False),
        sa.Column('cod_amount', sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column('status', sa.String(length=24), server_default='open', nullable=False),
        sa.Column('preferred_language', sa.String(length=16), nullable=True),
        sa.Column('city', sa.String(length=100), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("cod_amount >= 0 AND cod_amount <> 'NaN'", name='ck_shipment_amount'),
        sa.CheckConstraint("payment_mode IN ('COD', 'PREPAID')", name='ck_shipment_payment'),
        sa.CheckConstraint("status IN ('open', 'scheduled', 'delivered', 'returned', 'closed')", name='ck_shipment_status'),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('tenant_id', 'awb', name='uq_shipment_awb'),
        sa.UniqueConstraint('tenant_id', 'id', name='uq_shipment_tenant_id')
    )
    op.create_table('ndr_events',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.Column('shipment_id', sa.Uuid(), nullable=False),
        sa.Column('external_ndr_id', sa.String(length=100), nullable=False),
        sa.Column('reason_code', sa.String(length=64), nullable=False),
        sa.Column('attempt_no', sa.Integer(), nullable=False),
        sa.Column('attempted_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('ingested_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('processing_status', sa.String(length=24), server_default='received', nullable=False),
        sa.CheckConstraint("processing_status IN ('received', 'processing', 'processed', 'failed')", name='ck_ndr_processing'),
        sa.CheckConstraint('attempt_no > 0', name='ck_ndr_attempt'),
        sa.ForeignKeyConstraint(['tenant_id', 'shipment_id'], ['shipments.tenant_id', 'shipments.id'], name='fk_ndr_tenant_shipment', ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('shipment_id', 'id', name='uq_ndr_shipment_id'),
        sa.UniqueConstraint('tenant_id', 'external_ndr_id', name='uq_ndr_external')
    )
    op.create_table('opt_outs',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.Column('customer_fingerprint', sa.LargeBinary(), nullable=False),
        sa.Column('shipment_id', sa.Uuid(), nullable=True),
        sa.Column('opted_out_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('source', sa.String(length=32), nullable=False),
        sa.Column('sync_status', sa.String(length=16), server_default='pending', nullable=False),
        sa.CheckConstraint("sync_status IN ('pending', 'synced', 'failed')", name='ck_opt_out_sync'),
        sa.CheckConstraint('octet_length(customer_fingerprint) = 32', name='ck_opt_out_size'),
        sa.ForeignKeyConstraint(['tenant_id', 'shipment_id'], ['shipments.tenant_id', 'shipments.id'], name='fk_opt_out_tenant_shipment', ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('tenant_id', 'customer_fingerprint', name='uq_opt_out_identity')
    )
    op.create_index('ix_opt_out_shipment', 'opt_outs', ['shipment_id'], unique=False)
    op.create_table('conversations',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('shipment_id', sa.Uuid(), nullable=False),
        sa.Column('ndr_id', sa.Uuid(), nullable=False),
        sa.Column('language', sa.String(length=16), nullable=True),
        sa.Column('state', sa.String(length=32), server_default='open', nullable=False),
        sa.Column('owner', sa.String(length=16), server_default='agent', nullable=False),
        sa.Column('proposed_action', sa.String(length=40), nullable=True),
        sa.Column('pending_confirmation_id', sa.Uuid(), nullable=True),
        sa.Column('pending_payload_ciphertext', sa.LargeBinary(), nullable=True),
        sa.Column('first_contact_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('first_response_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_activity_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('reminder_due_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('reminder_sent_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('handed_off_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('resolution_outcome', sa.String(length=40), nullable=True),
        sa.Column('version', sa.Integer(), server_default='1', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("owner IN ('agent', 'human')", name='ck_conversation_owner'),
        sa.CheckConstraint("resolution_outcome IN ('reattempt','address_update','prepaid','rto','no_reply','close_politely','redirect','no_promise','opt_out')", name='ck_conversation_outcome'),
        sa.CheckConstraint("state IN ('open', 'awaiting_reply', 'awaiting_confirmation', 'handed_off', 'resolved')", name='ck_conversation_state'),
        sa.CheckConstraint('version > 0', name='ck_conversation_version'),
        sa.ForeignKeyConstraint(['shipment_id', 'ndr_id'], ['ndr_events.shipment_id', 'ndr_events.id'], name='fk_conversation_shipment_ndr', ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('ndr_id'),
        sa.UniqueConstraint('shipment_id', 'id', name='uq_conversation_shipment_id')
    )
    op.create_index('ix_conversation_reminder', 'conversations', ['reminder_due_at'], unique=False, postgresql_where=sa.text("reminder_due_at IS NOT NULL AND reminder_sent_at IS NULL AND resolved_at IS NULL AND owner = 'agent'"))
    op.create_table('messages',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('conversation_id', sa.Uuid(), nullable=False),
        sa.Column('sequence_no', sa.Integer(), nullable=False),
        sa.Column('sender', sa.String(length=16), nullable=False),
        sa.Column('masked_text', sa.String(), nullable=False),
        sa.Column('language', sa.String(length=16), nullable=True),
        sa.Column('sent_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('external_message_id', sa.String(length=120), nullable=True),
        sa.Column('model_name', sa.String(length=80), nullable=True),
        sa.Column('input_tokens', sa.Integer(), nullable=True),
        sa.Column('output_tokens', sa.Integer(), nullable=True),
        sa.Column('cost_inr', sa.Numeric(precision=14, scale=6), nullable=True),
        sa.CheckConstraint("cost_inr >= 0 AND cost_inr <> 'NaN'", name='ck_message_cost'),
        sa.CheckConstraint("sender IN ('customer','assistant','human','system')", name='ck_message_sender'),
        sa.CheckConstraint('input_tokens >= 0 AND output_tokens >= 0', name='ck_message_tokens'),
        sa.CheckConstraint('sequence_no > 0', name='ck_message_sequence'),
        sa.ForeignKeyConstraint(['conversation_id'], ['conversations.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('conversation_id', 'external_message_id', name='uq_message_external'),
        sa.UniqueConstraint('conversation_id', 'sequence_no', name='uq_message_sequence')
    )
    op.create_table('operations',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('shipment_id', sa.Uuid(), nullable=False),
        sa.Column('conversation_id', sa.Uuid(), nullable=False),
        sa.Column('action_type', sa.String(length=40), nullable=False),
        sa.Column('confirmation_id', sa.Uuid(), nullable=False),
        sa.Column('idempotency_key', sa.Uuid(), nullable=False),
        sa.Column('confirmed_payload_ciphertext', sa.LargeBinary(), nullable=True),
        sa.Column('status', sa.String(length=32), server_default='pending', nullable=False),
        sa.Column('attempt_count', sa.Integer(), server_default='0', nullable=False),
        sa.Column('next_retry_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('error_category', sa.String(length=32), nullable=True),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("error_category IN ('timeout','network','rate_limit','validation','auth','server','conflict','unknown')", name='ck_operation_error'),
        sa.CheckConstraint("status IN ('pending','processing','succeeded','failed','pending_reconciliation')", name='ck_operation_status'),
        sa.CheckConstraint('attempt_count >= 0', name='ck_operation_attempts'),
        sa.ForeignKeyConstraint(['shipment_id', 'conversation_id'], ['conversations.shipment_id', 'conversations.id'], name='fk_operation_shipment_conversation', ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('conversation_id', 'confirmation_id', name='uq_operation_confirmation'),
        sa.UniqueConstraint('idempotency_key'),
        sa.UniqueConstraint('shipment_id', 'conversation_id', 'id', name='uq_operation_context')
    )
    op.create_index('ix_operation_retry', 'operations', ['status', 'next_retry_at'], unique=False)
    # Retries may change execution state, never the customer's original decision.
    op.execute("""
        CREATE FUNCTION ndr_guard_confirmation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF ROW(NEW.id, NEW.shipment_id, NEW.conversation_id, NEW.action_type,
                   NEW.confirmation_id, NEW.idempotency_key, NEW.confirmed_payload_ciphertext)
               IS DISTINCT FROM
               ROW(OLD.id, OLD.shipment_id, OLD.conversation_id, OLD.action_type,
                   OLD.confirmation_id, OLD.idempotency_key, OLD.confirmed_payload_ciphertext)
            THEN
                RAISE EXCEPTION 'Confirmed operation fields are immutable' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER guard_confirmation BEFORE UPDATE ON operations
        FOR EACH ROW EXECUTE FUNCTION ndr_guard_confirmation()
    """)
    op.create_table('timeline_events',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('shipment_id', sa.Uuid(), nullable=False),
        sa.Column('conversation_id', sa.Uuid(), nullable=True),
        sa.Column('operation_id', sa.Uuid(), nullable=True),
        sa.Column('event_type', sa.String(length=48), nullable=False),
        sa.Column('sanitized_summary', sa.String(length=240), nullable=False),
        sa.Column('attempt_no', sa.Integer(), nullable=True),
        sa.Column('occurred_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint('attempt_no > 0', name='ck_timeline_attempt'),
        sa.CheckConstraint('operation_id IS NULL OR conversation_id IS NOT NULL', name='ck_timeline_context'),
        sa.ForeignKeyConstraint(['shipment_id', 'conversation_id', 'operation_id'], ['operations.shipment_id', 'operations.conversation_id', 'operations.id'], name='fk_timeline_operation', ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['shipment_id', 'conversation_id'], ['conversations.shipment_id', 'conversations.id'], name='fk_timeline_conversation', ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['shipment_id'], ['shipments.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_timeline_order', 'timeline_events', ['shipment_id', 'occurred_at', 'id'], unique=False)



def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_timeline_order', table_name='timeline_events')
    op.drop_table('timeline_events')
    op.drop_index('ix_operation_retry', table_name='operations')
    op.drop_table('operations')
    op.execute("DROP FUNCTION ndr_guard_confirmation()")
    op.drop_table('messages')
    op.drop_index('ix_conversation_reminder', table_name='conversations', postgresql_where=sa.text("reminder_due_at IS NOT NULL AND reminder_sent_at IS NULL AND resolved_at IS NULL AND owner = 'agent'"))
    op.drop_table('conversations')
    op.drop_index('ix_opt_out_shipment', table_name='opt_outs')
    op.drop_table('opt_outs')
    op.drop_table('ndr_events')
    op.drop_table('shipments')
    op.drop_table('brand_configs')
    op.drop_table('tenants')
