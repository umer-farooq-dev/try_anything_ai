import threading

from django.db import connection

from apps.localization import services
from apps.localization.models import Currency, LocalizationSettings


def test_P2_T14_concurrent_default_currency_changes_leave_one_row_with_one_default(committed_db):
    euro = Currency.objects.create(code="EUR", name="Euro", symbol="€")
    pound = Currency.objects.create(code="GBP", name="Pound", symbol="£")
    start, errors = threading.Barrier(2), []

    def change(currency):
        try:
            start.wait()
            services.set_defaults(currency=currency)
        except Exception as exc:  # noqa: BLE001 - surfaced by the assert below
            errors.append(exc)
        finally:
            connection.close()

    threads = [threading.Thread(target=change, args=(c,)) for c in (euro, pound)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert LocalizationSettings.objects.count() == 1
    assert LocalizationSettings.objects.get().default_currency_id in (euro.pk, pound.pk)
