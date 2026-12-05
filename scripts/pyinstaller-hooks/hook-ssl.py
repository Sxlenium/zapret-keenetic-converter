"""Bundle any certificate rejection policy shipped alongside the build runtime."""

from pathlib import Path
import ssl


datas = [(str(policy), ".") for policy in Path(ssl.__file__).parent.glob("*-rejected-cas.pem")]
