from cuid2 import cuid_wrapper

# Create CUID generator (matches Prisma's default ID generation)
_cuid_generator = cuid_wrapper()


def generate_cuid() -> str:
    """Generate a CUID2 identifier (compatible with Prisma @default(cuid()))"""
    return _cuid_generator()
