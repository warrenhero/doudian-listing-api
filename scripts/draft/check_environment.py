#!/usr/bin/env python3
"""Probe local dependencies only; no install, credentials, browser launch or account checks."""
import importlib.util,json,platform,shutil,sys

def probe():
 return {'python':sys.version.split()[0],'system':platform.system(),'python_executable':sys.executable,'lark_cli_available':shutil.which('lark-cli') is not None,'openpyxl_available':importlib.util.find_spec('openpyxl') is not None,'pillow_available':importlib.util.find_spec('PIL') is not None,'browser_connector':'must verify using current host Browser Use; not checked by this script','lark_identity_verified':False,'customer_cold_start_verified':False}
if __name__=='__main__':print(json.dumps(probe(),ensure_ascii=False,indent=2))
