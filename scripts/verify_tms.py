"""Run from the repository root with python -m scripts.verify_tms --live."""

import sys

from backend.app.integrations.tms import TMSClient, TMSError


def verify(client: TMSClient) -> bool:
    first = client.list_ndr_events()
    print("Total events reported:", first.total)
    print("First page size:", len(first.data))
    print("First continuation matches expected page:", first.next_page == 2)
    if not first.data or first.next_page in (None, first.page):
        return False
    second = client.list_ndr_events(page=first.next_page)
    print("Second page size:", len(second.data))
    distinct = {item.ndr_id for item in first.data + second.data}
    pages_ok = (
        first.total == second.total == 2000 and first.next_page == 2
        and len(first.data) == len(second.data) == 50 and len(distinct) == 100
    )
    print("Page checks passed:", pages_ok)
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
    return bool(pages_ok and matched and shipment.timeline and positive.can_deliver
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
