"""Exit codes (spec section 8) and the exceptions that carry them."""


EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
EXIT_PRECONDITION = 3
EXIT_DECLINED = 4
EXIT_VERIFY = 5


class ProgramError(Exception):
    exit_code = EXIT_FAILED


class Failure(ProgramError):
    exit_code = EXIT_FAILED


class WrongPassphrase(Failure):
    """cryptsetup says that no key slot takes the passphrase (its exit code 2)."""


class UsageError(ProgramError):
    """What the person typed does not name what the command needs; the message says what to type (section 8)."""
    exit_code = EXIT_USAGE


class PreconditionError(ProgramError):
    exit_code = EXIT_PRECONDITION


class Declined(ProgramError):
    exit_code = EXIT_DECLINED


class VerificationError(ProgramError):
    exit_code = EXIT_VERIFY


class ParseError(Failure):
    pass
