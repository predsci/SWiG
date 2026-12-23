#!/usr/bin/env python3
import os
import sys
import argparse
import subprocess
from pathlib import Path
import re
import h5py as h5
import numpy as np
import psi_io as ps

# INPUT:  - Map directory (use Path from pathlib to get full path)
#         - Output directory (default is new local folder called "output_swig")
#         - [Need rest of swig options to pass to the swig call]

def argParsing():
  parser = argparse.ArgumentParser(description='Run multiple maps through SWiG.')

  parser.add_argument('input_directory',
    help='Input directory of Br full-Sun magnetograms (h5).',
    type=str)

  parser.add_argument('-outdir',
    help='Directory where output will go.',
    dest='outdir',
    required=False,
    type=str)

  parser.add_argument('-swig_path',
    help='Path to swig.py.',
    dest='swig_path',
    required=False,
    type=str)

  parser.add_argument('-np',
    help='Number of MPI processes (ranks)',
    dest='np',
    type=int,
    default=1,
    required=False)

  parser.add_argument('-sw_model',
    help='Select solar wind model.',
    dest='sw_model',
    type=str,
    default='wsa2',
    required=False)

  parser.add_argument('-sw_model_params',
    help='Flags to pass to the solar wind model generation script eswim.py.\
          For WSA2:  -wsa2_vslow <#> -wsa2_vfast <#> -wsa2_c1 <#> -wsa2_c2 <#> -wsa2_c3_i <#> -wsa2_c4 <#> -wsa2_c5 <#>\
          For WSA1:  -wsa1_vslow <#> -wsa1_vfast <#> -wsa1_c1 <#> -wsa1_c2 <#> -wsa1_c3_i <#> -wsa1_c4 <#> -wsa1_vmax <#>\
          For DCHB:  -dchb_vslow <#> -dchb_vfast <#> -dchb_eps <#> -dchb_width <#>\
          For all models:  -rhofast <#> -tfast <#>',
    dest='sw_model_params',
    type=str,
    default='',
    required=False)

  parser.add_argument('-rss',
    help='Set source surface radius (default 2.5 Rs).',
    dest='rss',
    type=float,
    default=2.5,
    required=False)

  parser.add_argument('-r1',
    help='Set outer radius (default 21.5 Rs).',
    dest='r1',
    type=float,
    default=21.5,
    required=False)
    
  parser.add_argument('-r0_trace',
    help='Set inner radius to trace field lines to/from (default is 1.0).',
    dest='r0_trace',
    type=float,
    default=1.0,
    required=False)

  parser.add_argument('-noplot',
    help='Do not plot results',
    dest='plot_results',
    action='store_false',
    default=True,
    required=False)

  parser.add_argument('-clearPF',
    help='Delete PFSS+CS 3D solutions after each run.',
    dest='clearPF',
    action='store_true',
    default=False,
    required=False)

  parser.add_argument('-trace_res_pfss_fac',
    help='Increase resolution in theta and phi for tracing the PFSS by this factor, default is 2.0.',
    dest='trace_res_pfss_fac',
    type=float,
    default=2.0,
    required=False)

  parser.add_argument('-trace_interp_method',
    help='Set interpolation method:  1: Linear, 2: Cubic    (default 2)',
    dest='trace_interp_method',
    type=int,
    default=2,
    required=False)

  return parser.parse_args()

def run(args):

  # Get full path of input directory:
  input_directory = Path(args.input_directory).resolve()
  
  # Set default output directory if needed.
  args.outdir = Path(args.outdir or "./output_swig").resolve()
  args.outdir.mkdir(parents=True, exist_ok=True)

  # Get all files in input directory
  h5_files = sorted(input_directory.glob("*.h5"))

  if not h5_files:
    print("\nNo h5 files found.")
    sys.exit(1)

  args.swig_path = Path(args.swig_path or f"{sys.path[0]}/../swig.py").resolve()

  for h5_file in h5_files:
      process_file(args, h5_file)


def process_file(args, h5_file):
  idx_match = re.search(r"idx(\d{6})", str(h5_file))
  idx = idx_match.group(1) if idx_match else "999999"

  print(f"=> Running map: {h5_file.name}")
  
  swig_run_name = f"{Path(h5_file).stem}"
  
  swig_out_dir = Path(args.outdir) / swig_run_name

  r0_trace_str = f"-r0_trace {args.r0_trace}"
  
  params = args.sw_model_params.strip()
  params_part = f'-sw_model_params "{params}"' if params else ""
  
  command = (
    f'"{args.swig_path}" {h5_file} -rundir "{swig_out_dir}" -oidx {idx} '
    f'-np {args.np} -sw_model {args.sw_model} {r0_trace_str} '
    f'{params_part} -rss {args.rss} -r1 {args.r1} '
    f'-trace_res_pfss_fac {args.trace_res_pfss_fac} '
    f'-trace_interp_method {args.trace_interp_method} ')

  if not args.plot_results:
    command += "-noplot "
    
  if args.clearPF:
    command += "-clearPF "    
    
  print(f"=> swig command: {command}")

  ierr = subprocess.run(["bash", "-c", command])
  check_error_code(ierr.returncode, f"Failed: {command}")

def check_error_code(ierr,message):
  if ierr > 0:
    print(' ')
    print(message)
    print('Error code of fail : '+str(ierr))
    sys.exit(1)


def main():
  args = argParsing()
  run(args)

if __name__ == '__main__':
  main()
#
# ### Version 1.1.0, 08/19/2025, modified by RC:
#       - Removed -gpu option as POT3D auto-detects this now.
# ### Version 2.0.0, 09/18/2025, modified by RC:
#      - Added new swig options.
# ### Version 3.0.0, 11/10/2026, modified by RC:
#      - Changed output directory structure.
#      - Renamed rm3d to clearPF to conform to swig flag.
# ### Version 3.1.0, 12/23/2026, modified by RC:
#      - Added -trace_res_pfss_fac and -trace_interp_method; passed through to swig.py.
#
