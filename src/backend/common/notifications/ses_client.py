import boto3
import json
import logging
from botocore.exceptions import ClientError
from .config import NotificationConfig
from .address import single_mailbox

logger = logging.getLogger(__name__)

class SESClient:
    """
    DEPRECATED: SESClient is deprecated and preserved only as a legacy fallback.
    Please use PostmarkClient for all active notification sending.
    """

    def __init__(self, config=None):
        self.config = config or NotificationConfig()
        logger.warning("DEPRECATION_WARNING: SESClient is deprecated and should only be used as a legacy fallback. Please migrate to PostmarkClient.")
        self.region = "us-east-1"
        self.ses = None
        if not self.config.DRY_RUN:
            try:
                self.ses = boto3.client('ses', region_name=self.region)
            except Exception as e:
                logger.error(f"Failed to initialize SES client: {e}")

    def send_email(self, recipients, subject, body_text, body_html, event_key=None):
        """
        Sends email to recipients based on NOTIFICATION_MODE.
        Returns: { "delivered": bool, "mode": str, "message": str }
        """
        mode = self.config.NOTIFICATION_MODE

        # B1A: exactly one recipient per message (see PostmarkClient.send_email).
        if not isinstance(recipients, (list, tuple)) or len(recipients) != 1:
            logger.error("NOTIFICATION_REFUSED: a message must have exactly one recipient.")
            return {
                "delivered": False,
                "mode": mode,
                "provider": "ses",
                "message": "Notification refused: exactly one recipient per message is required.",
                "message_id": None
            }
        
        # 1. Handle Recipient Override for testing
        final_recipients = recipients
        if self.config.TEST_RECIPIENT_OVERRIDE:
            print("NOTIFICATION_OVERRIDE: destination replaced by the configured test recipient.")
            final_recipients = [self.config.TEST_RECIPIENT_OVERRIDE]

        # B1A: exactly one valid mailbox per actual destination (see PostmarkClient).
        intended = single_mailbox(recipients[0])
        destination = single_mailbox(final_recipients[0])
        if not intended or not destination:
            logger.error("NOTIFICATION_REFUSED: destination is not exactly one valid mailbox.")
            return {
                "delivered": False,
                "mode": mode,
                "provider": "ses",
                "message": "Notification refused: recipient is not a single valid mailbox.",
                "message_id": None
            }
        final_recipients = [destination]

        # 2. Prepare Log Data
        log_payload = {
            "event_key": event_key,
            "from": self.config.EMAIL_FROM,
            "to": final_recipients,
            "subject": subject,
            "mode": mode,
            "provider": "ses",
            "dry_run": self.config.DRY_RUN,
            "body_preview": body_text[:100] + "..." if body_text else ""
        }

        # 3. Dry Run / Disabled Global check
        if self.config.DRY_RUN or not self.config.ENABLED:
            print(f"NOTIFICATION_DRY_RUN_LOG: {json.dumps(log_payload)}")
            return {
                "delivered": False,
                "mode": mode,
                "provider": "ses",
                "message": "Notification logged only (Dry Run or Disabled).",
                "message_id": None
            }

        # 4. Handle Modes
        if mode == 'log_only':
            print(f"NOTIFICATION_LOG_ONLY: {json.dumps(log_payload)}")
            return {
                "delivered": False,
                "mode": mode,
                "provider": "ses",
                "message": "Notification logged only.",
                "message_id": None
            }

        if mode == 'ses_sandbox':
            # Check allowlist
            allowed = self.config.SES_SANDBOX_ALLOWED_RECIPIENTS + [self.config.ADMIN_EMAIL.lower()]
            unverified = [r for r in final_recipients if r.lower() not in allowed]
            
            if unverified:
                print(f"NOTIFICATION_BLOCK: SES Sandbox blocked unverified recipients: {unverified}")
                return {
                    "delivered": False,
                    "mode": mode,
                    "provider": "ses",
                    "message": "Email skipped because SES sandbox mode only allows verified recipients.",
                    "message_id": None
                }

        # 5. Live Send (ses_sandbox or ses_production)
        if not self.ses:
            logger.error("SES client not initialized. Cannot send live email.")
            return {
                "delivered": False,
                "mode": mode,
                "provider": "ses",
                "message": "Notification failed: SES client not initialized.",
                "message_id": None
            }

        try:
            response = self.ses.send_email(
                Destination={'ToAddresses': final_recipients},
                Message={
                    'Body': {
                        'Html': {'Charset': "UTF-8", 'Data': body_html},
                        'Text': {'Charset': "UTF-8", 'Data': body_text},
                    },
                    'Subject': {'Charset': "UTF-8", 'Data': subject},
                },
                Source=self.config.EMAIL_FROM
            )
            message_id = response['MessageId']
            print(f"NOTIFICATION_SUCCESS: Sent {event_key} via SES to {final_recipients}. MessageId: {message_id}")
            return {
                "delivered": True,
                "mode": mode,
                "provider": "ses",
                "message": "Email sent.",
                "message_id": message_id
            }

        except ClientError as e:
            logger.error(f"NOTIFICATION_FAILURE: Failed to send {event_key} via SES to {final_recipients}. Error: {e}")
            return {
                "delivered": False,
                "mode": mode,
                "provider": "ses",
                "message": f"Notification failed: {str(e)}",
                "message_id": None
            }
        except Exception as e:
            logger.error(f"NOTIFICATION_ERROR: Unexpected error sending {event_key} via SES. Error: {e}")
            return {
                "delivered": False,
                "mode": mode,
                "provider": "ses",
                "message": "Notification failed due to an unexpected error.",
                "message_id": None
            }
