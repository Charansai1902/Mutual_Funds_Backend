from django.core.management.base import BaseCommand

from apps.documents.document_service import purge_expired_documents


class Command(BaseCommand):
    help = "Purge KYC documents whose retention window has expired."

    def handle(self, *args, **options):
        purged_count = purge_expired_documents()
        self.stdout.write(self.style.SUCCESS(f"Purged {purged_count} expired KYC document(s)."))
