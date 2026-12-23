"""Run from the repository root with python -m scripts.verify_tms --live."""

import sys

from backend.app.integrations.tms import TMSClient, TMSError


def verify(client: TMSClient) -> bool:
    first = client.list_ndr_events()
    print("Total events reported:", first.total)
    print("First page size:", len(first.data))
    if not first.data:
        return False
    seen_pages, seen_ids = set(), set()
    page = first
    for index in range(2):
        seen_pages.add(page.page)
        expected = min(first.per_page, first.total - len(seen_ids))
        if (page.total != first.total or page.per_page != first.per_page
                or len(page.data) != expected):
            return False
        seen_ids.update(item.ndr_id for item in page.data)
        if len(seen_ids) != min((index + 1) * first.per_page, first.total):
            return False
        if (page.next_page is None) != (len(seen_ids) == first.total):
            return False
        if page.next_page in seen_pages:
            return False
        if page.next_page is None or index == 1:
            break
        page = client.list_ndr_events(page=page.next_page)
    print("Distinct events sampled:", len(seen_ids))
    awb = first.data[0].awb
    matched = client.get_ndr_by_awb(awb).awb == awb
    print("Lookup matched:", matched)
    shipment = client.get_shipment(awb)
    print("Shipment matched:", shipment.awb == awb)
    print("Timeline entries:", len(shipment.timeline))
    positive = client.check_pincode("560038")
    negative = client.check_pincode("000000")
    print("Positive example valid/serviceable:", positive.valid, positive.serviceable)
    print("Negative example valid/serviceable:", negative.valid, negative.serviceable)
    return bool(matched and shipment.awb == awb and shipment.timeline and positive.can_deliver
                and not negative.can_deliver)


def main() -> int:
    if sys.argv[1:] != ["--live"]:
        print("Live checks disabled. Use --live to opt in.")
        return 2
    client = None
    try:
        with TMSClient() as client:
            passed = verify(client)
            print("Verification passed:", passed)
            return 0 if passed else 1
    except TMSError as error:
        print("Failure category:", error.category)
    except Exception:
        print("Failure category: unexpected")
    finally:
        print("HTTP attempts:", client.request_count if client else 0)
    return 1


if __name__ == "__main__":
    sys.exit(main())
