# License and provenance review

The source project already contains the MIT license with ContextLite contributors as copyright holder; this release retains that license. No vendored third-party source or binary is included. Related-work links describe conceptual references, not claims of implementation equivalence. Core source is preserved byte-for-byte; this is a packaging review, not a legal determination of ownership.

Direct runtime dependencies: OpenAI Python (Apache-2.0), Pydantic (MIT), python-dotenv (BSD-3-Clause), NumPy (BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 per installed metadata), tiktoken (MIT), MCP Python SDK (MIT), FastAPI (MIT), Uvicorn (BSD-3-Clause), jsonschema (MIT). Development dependencies: pytest (MIT), pytest-asyncio (Apache-2.0), HTTPX (BSD-3-Clause). Dependencies are installed separately with their own notices. Exact installed distribution metadata is checked in the local release review; transitive dependencies retain their own terms.

Public visibility remains pending owner review, including authority to license all original contributions and synthetic benchmark content. This release makes no claim about ownership that cannot be established from source inspection.
