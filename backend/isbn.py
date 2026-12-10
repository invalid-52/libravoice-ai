"""Validate edition identifiers and derive equivalent ISBN-10/ISBN-13 forms."""
import re


def isbn_forms(value: str) -> tuple[str, ...]:
    digits = re.sub(r"[\s-]", "", re.sub(r"^ISBN(?:-1[03])?:?\s*", "", value.strip(), flags=re.I)).upper()
    if re.fullmatch(r"[0-9]{9}[0-9X]", digits):
        if sum((10-i) * (10 if c == "X" else int(c)) for i,c in enumerate(digits)) % 11:
            return ()
        body = "978" + digits[:9]
        check = -sum(int(c) * (1 if i%2 == 0 else 3) for i,c in enumerate(body)) % 10
        return body + str(check), digits
    if not re.fullmatch(r"97[89][0-9]{10}", digits):
        return ()
    if sum(int(c) * (1 if i%2 == 0 else 3) for i,c in enumerate(digits)) % 10:
        return ()
    if digits.startswith("979"):
        return (digits,)
    body = digits[3:12]
    check = -sum((10-i) * int(c) for i,c in enumerate(body)) % 11
    return digits, body + ("X" if check == 10 else str(check))
