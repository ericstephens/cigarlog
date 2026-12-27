"""Field types shared by the request schemas."""
from typing import Annotated

from pydantic import HttpUrl, PlainSerializer

# HttpUrl validates to a Url object, which asyncpg refuses to bind to a text
# column. Dump it as a string so model_dump() output can go straight to the ORM.
WebsiteUrl = Annotated[HttpUrl, PlainSerializer(str, return_type=str)]
