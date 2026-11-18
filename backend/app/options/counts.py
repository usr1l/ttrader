"""Expose original count availability from snapshot and unusual-options rows."""


def count_fields(volume: int | None, open_interest: int | None, legacy: bool) -> dict:
    fields = {}
    for name, value in (("volume", volume), ("open_interest", open_interest)):
        if value is None:
            status = "missing"
        elif legacy and value == 0:
            status = "legacy_ambiguous_zero"
            value = None
        else:
            status = "reported"
        fields[name] = value
        fields[name + "_status"] = status
    return fields
