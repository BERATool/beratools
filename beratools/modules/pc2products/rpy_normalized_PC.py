import os
import time

from beratools.modules.pc2products.r_interface import configure_r_environment
from beratools.utility.tool_args import compose_tool_kwargs, to_bool

configure_r_environment()
import beratools.modules.pc2products.r_common as r_common  # noqa: E402


def rpy_normalized_PC(in_las_folder,
                      out_folder,
                      style,
                      processes=0,
                      buffer=30.0,
                      tiling="auto",
                      skip_existing:bool=False,
                      laz:bool=False,
                      **kwargs, ):

    tiling = r_common.check_tiling(tiling)
    buffer = float(buffer)
    if buffer < 0:
        raise ValueError(f"buffer must be 0 or more metres, not {buffer}")
    r_common.check_las_files_existence(in_las_folder)
    r_common.check_las_out_folder_existence(out_folder)
    packages = ['lidR', 'gstat', 'rlas', 'future', 'terra', 'sp','raster','stars','sf']
    try:
        r_common.check_r_packages_installation(packages, r_common.OPTIONAL_WORKER_PACKAGES)
    except Exception as e:
        print(f"Failed to verify R packages: {e}")
        raise
    if style not in ["tin", "idw", "kriging"]:
        print("Warning! invalid algorithm, default algorithm will be used.")
        style = "tin"

    if not os.path.exists(out_folder):
        print("Warning! Cannot locate output folder, It will be created.")
        os.makedirs(out_folder)

    print("Checking input parameters....Done")

    max_workers = r_common.r_max_workers(processes)

    # assign R script file to local variable
    Beratools_R_script = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'r_scripts_collection.r')
    # Defining the R script and loading the instance in Python
    r_common.r['source'](Beratools_R_script)

    # Loading the function defined in R script.
    if style == "tin":
        r_normalized_PC = r_common.robjects.globalenv['normalized_lidar_tin']
    elif style == "idw":
        r_normalized_PC = r_common.robjects.globalenv['normalized_lidar_knnidw']
    else:
        r_normalized_PC = r_common.robjects.globalenv['normalized_lidar_kriging']
    # Invoking the R function
    r_normalized_PC(in_las_folder, out_folder,  max_workers, r_common.free_memory(), tiling,
                    to_bool(skip_existing), buffer, to_bool(laz))

if __name__ == '__main__':

    start_time = time.time()

    print("Checking input parameters....")
    kwargs = compose_tool_kwargs("rpy_normalized_PC")

    rpy_normalized_PC(**kwargs)

    print('Normalization process is done in {} seconds'
          .format(round(time.time() - start_time, 5)))



