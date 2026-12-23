#!/usr/bin/env python3
import os
import sys
import subprocess
import numpy as np
import argparse
from scipy.interpolate import RegularGridInterpolator
import time
from collections import defaultdict
#
import psi_io as ps

########################################################################
#  MAG_TRACE_ANALYSIS #
########################################################################
#
# INPUT:   Directory of run (where PFSS and CS were done)
# OUTPUT:  expfac_rss_at_r1.h5, dchb_at_r1.h5  (for solar wind models)
#          ofm_r0.h5, slogq_r0.h5 (for plotting/analysis) 
#
########################################################################
#          Predictive Science Inc.
#          www.predsci.com
#          San Diego, California, USA 92121
########################################################################
# Copyright 2024 Predictive Science Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#    http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or
# implied.
# See the License for the specific language governing permissions and
# limitations under the License.
########################################################################

# Timing stuff.
t = defaultdict(float)
c = defaultdict(int)
timer_vec = {}
def begin_timer(name):
    timer_vec[name] = time.perf_counter()
def end_timer(name):
    t[name] += time.perf_counter() - timer_vec.pop(name)
    c[name] += 1
def report_timings(total_name="wall",directory="."):
    total = t.get(total_name, sum(t.values()))
    named = sum(sec for name, sec in t.items() if name != total_name)
    other = total - named
    lines = [f"{'Name':<30} {'Calls':>6} {'Time':>10} {'%':>7}","-" * 56,]
    items = [(name, sec) for name, sec in t.items() if name != total_name]
    items.append(("Other", other))
    for name, sec in sorted(items, key=lambda x: -x[1]):
        pct = sec / total * 100 if total else 0
        calls = c.get(name, "")
        lines.append(f"{name:<30} {str(calls):>6} {sec:>10.3f} {pct:>6.1f}%")
    lines.append("-" * 56)
    lines.append(f"{'TOTAL':<30} {'':>6} {total:>10.3f} {'100.0%':>7}")
    with open(f"{directory}/mag_trace_analysis_timing.out", "w") as f:
        f.write("\n".join(lines) + "\n")


def argParsing():
  parser = argparse.ArgumentParser(description='Get magnetic field tracing analysis quantities given a PFSS and CS coronal solution.')

  parser.add_argument('rundir',
    help='Directory of run (where PFSS and CS were computed)',
    type=str)

  parser.add_argument('-r0_trace',
    help='Set inner radius to trace field lines to/from (default is rmin of PFSS).  NOTE: This makes quantities like OFM, slogQ, and expfac at r0_trace, not r0.',
    dest='r0_trace',
    type=float,
    default=1.0,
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

def get_sed_command():
  """Detect which sed command to use and return appropriate arguments.
  
  Returns: (sed_cmd, suffix_args) where suffix_args is [''] for BSD sed or [] for GNU sed
  """
  # First check if gsed (GNU sed) is available
  result = subprocess.run(['which', 'gsed'], capture_output=True, text=True)
  if result.returncode == 0:
    return ('gsed', [])
  
  # Check if system sed is GNU sed by testing --version flag
  result = subprocess.run(['sed', '--version'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
  if result.returncode == 0:
    # GNU sed supports --version
    return ('sed', [])
  else:
    # BSD sed (macOS) doesn't support --version and requires '' after -i
    return ('sed', [''])

# Cache the sed command detection
_sed_cmd, _sed_suffix = get_sed_command()

def sed(match,value,file):
  match_pattern = '.*' + match + '=.*'
  replace_pattern = '  ' + match + '=' + value
  sed_directive = f's@{match_pattern}@{replace_pattern}@'
  cmd = [_sed_cmd, '-i'] + _sed_suffix + [sed_directive, file]
  ierr = subprocess.run(cmd).returncode
  check_error_code(ierr, 'Failed on sed of '+match+' in '+file)

def run(args):

  print('===========================================')
  print('===========================================')
  print('=> Starting Magnetic field trace analysis')
  print('===========================================')
  print('===========================================')

  # Get path of the rsrc directory where the template
  # MAPFL input files reside.
  # Here, assume this script is in the "bin" folder of SWiG.
  bindir = sys.path[0]
  rsrcdir = bindir+'/../rsrc/'

  # Get filenames of template input files.
  pfss_file = rsrcdir+'mapfl_pfss.in'
  cs_file   = rsrcdir+'mapfl_cs.in'  
  print('=> MAPFL input template used for PFSS: '+pfss_file)
  print('=> MAPFL input template used for CS:   '+cs_file)

  mapfl=bindir+'/../mapfl/bin/mapfl'

  # Change directory to the run directory.
  os.chdir(args.rundir)

  # 1) Trace PFSS backward from rss to r0:
  #  - theta coords            -> rss_r0_t.h5
  #  - phi coords              -> rss_r0_p.h5
  #  - expansion factor at rss -> expfac_rss_r0.h5
  #  - Make OFM from r0 to rss -> ofm_r0.h5 (-1, 0 1)

  # Setup the PFSS MAPFL tracing:
  print("=> Running MAPFL on PFSS solution... ")
  os.chdir("pfss")
  ierr = os.system('cp '+pfss_file+' mapfl.in')
  check_error_code(ierr,'Failed on copy of '+pfss_file+' to mapfl.in')

  tvec, pvec, _ = ps.rdhdf_2d('br_input_tp.h5')
  ntss = len(tvec)
  npss = len(pvec)
  
  # Set the tracing height:
  sed('ch_map_r',str(args.r0_trace),'mapfl.in')
  sed('domain_r_min',str(args.r0_trace),'mapfl.in')
  
  # Set the tracing resolution:
  sed('ntss',str(int((ntss // 2 * 2) * args.trace_res_pfss_fac + (ntss % 2))),'mapfl.in')
  sed('npss',str(int((npss // 2 * 2) * args.trace_res_pfss_fac + (npss % 2))),'mapfl.in')

  # Set the tracing interp method:
  if (args.trace_interp_method == 1):
    sed('cubic',".false.",'mapfl.in')
  elif (args.trace_interp_method == 2):
    sed('cubic',".true.",'mapfl.in')
  else:
    print("Invalid interp method!  Setting to 2...")
    sed('cubic',".true.",'mapfl.in')
  
  # Run trace:
  begin_timer("MapFL (PFSS)")
  Command=mapfl +' 1>mapfl.log 2>mapfl.err'
  print('   Command: '+Command)
  ierr = subprocess.run(["bash","-c",Command])
  check_error_code(ierr.returncode,'Failed : '+Command)
  line_to_check='A field line did not reach'
  check_file_for_line(line_to_check,'mapfl.log','Failed : A field line did not reach R0 or R1.')
  print("    ...done!")
  os.chdir("..")
  end_timer("MapFL (PFSS)")

  # 2) Trace CS backwards from r1 to rss:
  #  - theta coords -> r1_rss_t.h5
  #  - phi coords   -> r1_rss_p.h5

  # Setup the CS MAPFL tracing:
  print("=> Running MAPFL on CS solution...")
  os.chdir("cs")
  ierr = os.system('cp '+cs_file+' mapfl.in')
  check_error_code(ierr,'Failed on copy of '+cs_file+' to mapfl.in')

  # Set the tracing resolution:
  sed('ntss', str(ntss), 'mapfl.in')
  sed('npss', str(npss), 'mapfl.in')

  # Set the tracing interp method:
  if (args.trace_interp_method == 1):
    sed('cubic',".false.",'mapfl.in')
  elif (args.trace_interp_method == 2):
    sed('cubic',".true.",'mapfl.in')
  else:
    print("Invalid interp method!  Setting to 2...")
    sed('cubic',".true.",'mapfl.in')

  begin_timer("MapFL (SCS)")
  Command=mapfl +' 1>mapfl.log 2>mapfl.err'
  print('   Command: '+Command)
  ierr = subprocess.run(["bash","-c",Command])
  check_error_code(ierr.returncode,'Failed : '+Command)
  line_to_check='A field line did not reach'
  check_file_for_line(line_to_check,'mapfl.log','Failed : A field line did not reach R0 or R1.')
  print("    ...done!")
  os.chdir("..")
  end_timer("MapFL (SCS)")

  print("=> Reading in trace results for processing...")
  # Read in all required tracing results:
  t_r1_rss,        p_r1_rss,        r1_rss_t      = ps.rdhdf_2d('cs/r1_rss_t.h5')
  _,               _,               r1_rss_p      = ps.rdhdf_2d('cs/r1_rss_p.h5')
  t_br_r1_cs,      p_br_r1_cs,      br_r1_cs      = ps.rdhdf_2d('cs/br_r1_cs.h5')
  t_br_rss_pm_cs,  p_br_rss_pm_cs,  br_rss_pm_cs  = ps.rdhdf_2d('cs/br_rss_pm_cs.h5')
  t_expfac_rss_r0, p_expfac_rss_r0, expfac_rss_r0 = ps.rdhdf_2d('pfss/expfac_rss_r0.h5')

  print("=> Projecting expansion factor at RSS out to R1...")
  begin_timer("Projection/Interp")
  # Get expansion factor at r1 through interpolation:
  expfac_r1_r0 = slice_tp(t_expfac_rss_r0, p_expfac_rss_r0, expfac_rss_r0, r1_rss_t, r1_rss_p)
  end_timer("Projection/Interp")
  ps.wrhdf_2d('expfac_rss_at_r1.h5', p_r1_rss, t_r1_rss, np.transpose(expfac_r1_r0))
  print("   ...wrote file: expfac_rss_at_r1.h5")

  print("=> Calculating the distance to open field boundaries (DCHB)... ")
  print("   (automatically projecting DCHB at R0 to RSS)")
  # Get DCHB at rss:
  begin_timer("DCHB")
  ierr = os.system(bindir+'/ch_distance.py -t pfss/rss_r0_t.h5 -p pfss/rss_r0_p.h5 -force_ch -chfile pfss/ofm_r0.h5 -dfile pfss/dchb_rss.h5')
  check_error_code(ierr,'Failed on : '+bindir+'/ch_distance.py -t pfss/rss_r0_t.h5 -p pfss/rss_r0_p.h5 -force_ch -chfile pfss/ofm_r0.h5 -dfile pfss/dchb_rss.h5')
  end_timer("DCHB")
  t_dchb_rss,      p_dchb_rss,      dchb_rss     = ps.rdhdf_2d('pfss/dchb_rss.h5')

  print("=> Projecting DCHB at RSS out to R1...")
  # Get DCHB at r1 through interpolation:  
  begin_timer("Projection/Interp")
  dchb_r1 = slice_tp(t_dchb_rss, p_dchb_rss, dchb_rss, r1_rss_t, r1_rss_p) 
  end_timer("Projection/Interp")
  ps.wrhdf_2d('dchb_at_r1.h5', p_r1_rss, t_r1_rss, np.transpose(dchb_r1))
  print("   ...wrote file: dchb_at_r1.h5")

  print("=> Using RSS->R1 tracings to assign polarity to CS Br at R1...")
  # Make 2D mesh grids of tracing coordinates from r1 to rss:
  mesh_r1_trace_t, mesh_r1_trace_p = np.meshgrid(t_r1_rss,p_r1_rss)
  begin_timer("Projection/Interp")
  # Interpolate br_cs_r1 to tracing mesh:
  br_r1_unsigned = slice_tp(t_br_r1_cs, p_br_r1_cs, br_r1_cs, mesh_r1_trace_t, mesh_r1_trace_p) 
  # Get br_rss mapped to r1:
  br_rss_mapped_to_r1 = slice_tp(t_br_rss_pm_cs, p_br_rss_pm_cs, br_rss_pm_cs, r1_rss_t, r1_rss_p)
  end_timer("Projection/Interp")
  # Use the sign of the mapped br_rss to set the sign of the br_r1:
  polarity_ss_mapped_to_r1 = np.sign(br_rss_mapped_to_r1)
  br_r1 = br_r1_unsigned*polarity_ss_mapped_to_r1
  ps.wrhdf_2d('br_r1.h5', p_r1_rss, t_r1_rss, np.transpose(br_r1))
  print("   ...wrote file: br_r1.h5")
  
  print('===========================================')
  print('===========================================')
  print('=> Magnetic field trace analysis complete!')
  print('===========================================')
  print('===========================================')

def slice_tp(t_f,p_f,f,t,p):
  # Extend domain to deal with periodic phi
  p_f_extended, f_extended = extend_periodic_tp(p_f,f)

  interp = RegularGridInterpolator((p_f_extended, t_f), f_extended, bounds_error=False, fill_value=0)
  coords=np.column_stack((p.flatten(), t.flatten()))
  values=(interp((coords))).reshape(p.shape)
  return values

def extend_periodic_tp(xvec,data):
  # Detect type of periodicity and return extended data and scale.
  tol=1e-6
  if (np.abs(xvec[-1]-xvec[0]-2*np.pi)<=tol):
    # Assume 1-point overlap...
    data = np.delete(data, 0, 0)
    xvec = np.delete(xvec, 0, 0)
  elif ((xvec[-1]-xvec[0])>2*np.pi+tol and (xvec[-2]-xvec[1])<2*np.pi-tol):
    # Assume 2-point overlap...
    data = np.delete(data, 0, 0)
    xvec = np.delete(xvec, 0, 0)
    data = np.delete(data, len(xvec)-1, 0)
    xvec = np.delete(xvec, len(xvec)-1, 0)
  data = np.append(data,np.append(data,data,0),0)
  xvec = np.append(xvec-2*np.pi,np.append(xvec,xvec+2*np.pi))
  return xvec,data

def check_error_code(ierr,message):
  if ierr > 0:
    print(' ')
    print(message)
    print('Error code of fail : '+str(ierr))
    sys.exit(1)

def check_file_for_line(line_to_check,file,message):
  Command='grep "'+line_to_check+'" '+file
  ierr = subprocess.run(["bash","-c",Command],stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
  ierr = 1 if ierr.returncode == 0 else 0
  check_error_code(ierr,message)

def main():
  begin_timer("wall")
  args = argParsing()
  run(args)
  end_timer("wall")
  report_timings(total_name="wall",directory=".")

if __name__ == '__main__':
  main()

########################################################################
#
# ### CHANGELOG
#
# ### Version 1.0.0, 04/18/2024, modified by RC:
#       - Initial versioned version.
#
# ### Version 2.0.0, 09/18/2025, modified by RC:
#       - Added r0_trace to set lower trace radius.
#
# ### Version 2.1.0, 11/05/2025, modified by MS:
#       - MAPFL resolution is now autoset based on the POT3D run size.
#       - Changed sed command so it can also work on macOS.
#
# ### Version 2.2.1, 12.23.2026, modified by RC:
#       - Added tracing resolution and method flags.
#       - Added timers.
#
########################################################################
