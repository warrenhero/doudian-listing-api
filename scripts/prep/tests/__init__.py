import os
import tempfile

os.environ["ANGE_BINDING_FILE"] = os.path.join(tempfile.mkdtemp(), "binding.json")
