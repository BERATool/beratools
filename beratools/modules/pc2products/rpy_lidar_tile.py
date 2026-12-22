import os
import time

from beratools.modules.pc2products.r_interface import configure_r_environment
from beratools.utility.tool_args import compose_tool_kwargs, to_bool

configure_r_environment()
import beratools.modules.pc2products.r_common as r_common  # noqa: E402


def rpy_lidar_tile(in_las_folder,
            out_folder,
            buffer=30.0,
            tile_size=0.0,
            laz:bool=False,
            skip_existing:bool=False,
            processes=0,
            **kwargs,):
    """
    Split the LiDAR files of a folder into tiles sized by the point density.

    INPUT: LiDAR folder, output folder, buffer the tiles are sized for (m), fixed tile size (m, 0 to
    size by density), LAZ output, skip tiles already written
    returnValue: none; the tiles, tiles.csv and the tiles' .lax files are written to out_folder
    """
    r_common.check_las_files_existence(in_las_folder)
    r_common.check_las_out_folder_existence(out_folder)
    if float(buffer) < 0:
        raise ValueError(f"buffer must be 0 or more, got {buffer}")
    if float(tile_size) < 0:
        raise ValueError(f"tile_size must be 0 (size by density) or more, got {tile_size}")
    packages = ['lidR', 'rlas', 'future']
    try:
        r_common.check_r_packages_installation(packages, r_common.OPTIONAL_WORKER_PACKAGES)
    except Exception as e:
        print(f"Failed to verify R packages: {e}")
        raise

    print("Checking input parameters....Done")

    # assign R script file to local variable
    Beratools_R_script = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'r_scripts_collection.r')
    # Defining the R script and loading the instance in Python
    r_common.r['source'](Beratools_R_script)

    lidar_tile_algorithm = r_common.robjects.globalenv['lidar_tile']
    lidar_tile_algorithm(in_las_folder, out_folder, float(buffer), float(tile_size), to_bool(laz),
                         r_common.r_max_workers(processes), r_common.free_memory(), to_bool(skip_existing))


if __name__ == '__main__':

    start_time = time.time()

    print("Checking input parameters....")
    kwargs = compose_tool_kwargs("rpy_lidar_tile")

    rpy_lidar_tile(**kwargs)

    print('LiDAR tiling is done in {} seconds'
          .format(round(time.time() - start_time, 5)))
