import os
import time

from beratools.modules.pc2products.r_interface import configure_r_environment
from beratools.utility.tool_args import compose_tool_kwargs, to_bool

configure_r_environment()
import beratools.modules.pc2products.r_common as r_common  # noqa: E402


def rpy_gnd_csf(in_las_folder,
            out_folder,
            slope:bool=False,
            class_threshold=0.5,
            cloth_resolution=1.0,
            rigidness=1,
            processes=1,
            tiling="auto",
            skip_existing:bool=False,
            laz:bool=False,
            **kwargs,):
    """
    Classify the ground points of LiDAR data with the Cloth Simulation Filter (CSF).

    INPUT: LiDAR folder, output folder, slope (steep terrain), class threshold, cloth resolution,
    rigidness, tiling, skip existing outputs, laz (write LAZ instead of LAS)
    returnValue: none; the ground-classified LiDAR files are written to out_folder
    """
    tiling = r_common.check_tiling(tiling)
    r_common.check_las_files_existence(in_las_folder)
    r_common.check_las_out_folder_existence(out_folder)
    packages = ['lidR', 'RCSF', 'rlas', 'future', 'terra', 'sp','raster','stars','sf']
    try:
        r_common.check_r_packages_installation(packages, r_common.OPTIONAL_WORKER_PACKAGES)
    except Exception as e:
        print(f"Failed to verify R packages: {e}")
        raise

    print("Checking input parameters....Done")

    max_workers = r_common.r_max_workers(processes)

    # assign R script file to local variable
    Beratools_R_script = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'r_scripts_collection.r')
    # Defining the R script and loading the instance in Python
    r_common.r['source'](Beratools_R_script)

    is_gnd_classified = [
        list(r_item)[0] for r_item in r_common.robjects.globalenv["detect_class"](in_las_folder, 2)
    ]
    rest = False
    if False not in is_gnd_classified:
        rest=True
        print("Classified LiDAR data detected, process will rest and overwrite existing PC...")
    else:
        print("The LiDAR data will being classified......")
    classify_gnd_csf_algorith = r_common.robjects.globalenv['classify_gnd_csf']
    classify_gnd_csf_algorith(in_las_folder, out_folder, to_bool(slope), float(class_threshold),
                              float(cloth_resolution),int(rigidness),
                              max_workers,bool(rest),
                              r_common.free_memory(), tiling, to_bool(skip_existing),
                              to_bool(laz))

if __name__ == '__main__':

    start_time = time.time()

    print("Checking input parameters....")
    kwargs = compose_tool_kwargs("rpy_gnd_csf")

    rpy_gnd_csf(**kwargs)

    print('LiDAR classification is done in {} seconds'
          .format(round(time.time() - start_time, 5)))

