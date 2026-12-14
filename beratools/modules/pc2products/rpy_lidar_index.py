import os
import time

from beratools.modules.pc2products.r_interface import configure_r_environment
from beratools.utility.tool_args import compose_tool_kwargs, to_bool

configure_r_environment()
import beratools.modules.pc2products.r_common as r_common  # noqa: E402


def rpy_lidar_index(in_las_folder,
            overwrite:bool=False,
            processes=0,
            **kwargs,):
    """
    Build the .lax spatial index of every LAS/LAZ file in the folder that has none.

    INPUT: LiDAR folder, overwrite (rebuild existing indexes)
    returnValue: none; the .lax files are written next to the LiDAR files
    """
    r_common.check_las_files_existence(in_las_folder)
    packages = ['lidR', 'rlas']
    try:
        r_common.check_r_packages_installation(packages)
    except Exception as e:
        print(f"Failed to verify R packages: {e}")
        raise

    print("Checking input parameters....Done")

    # assign R script file to local variable
    Beratools_R_script = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'r_scripts_collection.r')
    # Defining the R script and loading the instance in Python
    r_common.r['source'](Beratools_R_script)

    lidar_index_algorithm = r_common.robjects.globalenv['lidar_index']
    lidar_index_algorithm(in_las_folder, r_common.r_max_workers(processes), to_bool(overwrite))


if __name__ == '__main__':

    start_time = time.time()

    print("Checking input parameters....")
    kwargs = compose_tool_kwargs("rpy_lidar_index")

    rpy_lidar_index(**kwargs)

    print('LiDAR spatial index is done in {} seconds'
          .format(round(time.time() - start_time, 5)))
