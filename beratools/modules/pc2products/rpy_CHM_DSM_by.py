import os
import time

from beratools.modules.pc2products.r_interface import configure_r_environment
from beratools.utility.tool_args import compose_tool_kwargs, to_bool

configure_r_environment()
import beratools.modules.pc2products.r_common as r_common  # noqa: E402


def rpy_chm_dsm_by(in_las_folder,
            out_folder,
            style,
            cell_size=0.0,
            processes=0,
            tiling="auto",
            skip_existing:bool=False,
            **kwargs,):

    tiling = r_common.check_tiling(tiling)
    r_common.check_las_files_existence(in_las_folder)
    r_common.check_las_out_folder_existence(out_folder)
    packages = ['lidR','gstat',  'rlas', 'future', 'terra', 'sp','raster','stars','sf']
    try:
        r_common.check_r_packages_installation(packages, r_common.OPTIONAL_WORKER_PACKAGES)
    except Exception as e:
        print(f"Failed to verify R packages: {e}")
        raise
    if style not in ["tin", "pitfree"]:
        print("[Warning!] invalid algorithm, default algorithm will be used.")
        style = "tin"

    if not os.path.exists(out_folder):
        print("[Warning!] Cannot locate output folder, It will be created.")
        os.makedirs(out_folder)

    print("Checking input parameters....Done")

    # assign R script file to local variable
    Beratools_R_script = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'r_scripts_collection.r')
    # Defining the R script and loading the instance in Python
    r_common.r['source'](Beratools_R_script)

    if cell_size == 0.0:
        print("[INFO] No cell size given, the cell size will be estimated from the LiDAR data.")
        from rpy2.rinterface_lib import callbacks
        old_print = callbacks.consolewrite_print
        old_warn = callbacks.consolewrite_warnerror
        try:
            callbacks.consolewrite_print = lambda x: None
            callbacks.consolewrite_warnerror = lambda x: None
            find_cellsize_algorithm = r_common.robjects.globalenv['pd2cellsize']
            results = find_cellsize_algorithm(in_las_folder)
        finally:
            callbacks.consolewrite_print = old_print
            callbacks.consolewrite_warnerror = old_warn
        cell_size=float(results.rx2("cell_size")[0])

    is_normalized = bool(r_common.robjects.globalenv['detect_normalized'](in_las_folder)[0])
    if is_normalized:
        print("[INFO]: LiDAR data is normalized, the output will be CHM.")
    else:
        print("[INFO]: LiDAR data is not normalized, the output will be DSM.")

    # Loading the function defined in R script.
    if style == "tin":
        r_chm_dsm_by_algorithm = r_common.robjects.globalenv['chm_dsm_by_tin']
    else:
        r_chm_dsm_by_algorithm = r_common.robjects.globalenv['chm_dsm_by_pitfree']

    # Invoking the R function
    r_chm_dsm_by_algorithm(in_las_folder, out_folder, cell_size, is_normalized,
                           r_common.r_max_workers(processes),
                           r_common.free_memory(), tiling, to_bool(skip_existing))


if __name__ == '__main__':

    start_time = time.time()

    print("Checking input parameters....")
    kwargs = compose_tool_kwargs("rpy_CHM_DSM_by")

    rpy_chm_dsm_by(**kwargs)

    print('CHM/DSM process is done in {} seconds'
          .format(round(time.time() - start_time, 5)))



