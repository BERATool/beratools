# lidR plots a map of the catalog's tiles at the start of every run with progress on, which the
# tools turn on for the "Chunk 3 of 7" lines the GUI reads, even when R isn't interactive. Under
# the GUI, R starts interactive and only then is set otherwise (see r_common.initialize_r), so its
# device stayed the screen: a window opened, kept repainting ("flashing") while R was busy and
# showed nothing the GUI uses. Non-interactive, plots now go to a null device; R left interactive
# (BERATOOLS_R_GRAPHICS=1) still draws the live map.
if (!interactive()) options(device = function(...) grDevices::pdf(NULL))

# lidR's readLAScatalog(in_las_folder, ...), saying so first: it opens every file to read its
# header, which for thousands of files on a slow or network drive takes minutes, and the tools
# printed nothing meanwhile. Every tool reads its catalog with this.
read_catalog <- function(in_las_folder, ...) {
    n <- if (length(in_las_folder) == 1 && dir.exists(in_las_folder)) {
        length(list.files(in_las_folder, pattern = "\\.la[sz]$", ignore.case = TRUE))
    } else length(in_las_folder)
    print(paste0("Reading the headers of ", n, " LiDAR file(s)..."))
    flush.console()
    t0 <- Sys.time()
    ctg <- lidR::readLAScatalog(in_las_folder, ...)
    secs <- as.numeric(Sys.time() - t0, units = "secs")
    if (secs >= 10) print(paste0("Read the headers in ", round(secs), " s."))
    ctg
}

#############################################################
# Only the files' headers and the first file are read, so no R workers are started
las_info <- function(in_las_folder)
{
    library(lidR)
    library(sf)
    library(units)

    print("Loading LiDAR data...")
    cat(sprintf("R_PROGRESS:%d\n",round(0.20 * 100)))
    flush.console()
    ctg <- read_catalog(
        in_las_folder,
        filter = "-drop_class 7"
    )

    print(
        paste0(
            "Data format: v",
            ctg@data$Version.Major[1],
            ".",
            ctg@data$Version.Minor[1]
        )
    )

    # CRS information
    crs_info <- sf::st_crs(ctg)

    if (is.null(crs_info) || is.na(crs_info$wkt))
    {
        print("CRS: Unknown")
    }
    else
    {
        if (!is.na(crs_info$epsg))
        {
            print(paste0("EPSG: ", crs_info$epsg))
        }

        if (!is.null(crs_info$Name))
        {
            print(paste0("CRS: ", crs_info$Name))
        }

        if (!is.null(crs_info$ud_unit))
        {
            print(
                paste0(
                    "Units: ",
                    units::deparse_unit(crs_info$ud_unit)
                )
            )
        }
    }

    print(
        paste0(
            "Extent: ",
            round(min(ctg@data$Min.X), 2), " ",
            round(max(ctg@data$Max.X), 2), " ",
            round(min(ctg@data$Min.Y), 2), " ",
            round(max(ctg@data$Max.Y), 2)
        )
    )

    area_m2 <- as.numeric(st_area(ctg))

    print(
        paste0(
            "Area: ",
            round(area_m2 / 1000000, 2),
            " km²"
        )
    )

    total_pts <- sum(ctg@data$Number.of.point.records)

    print(
        paste0(
            "Total Points: ",
            format(total_pts, big.mark = ",")
        )
    )

    print(
        paste0(
            "Density: ",
            round(total_pts / area_m2, 2),
            " pts/m²"
        )
    )

    print(
        paste0(
            "Total Files: ",
            length(ctg@data$filename)
        )
    )
    cat(sprintf("R_PROGRESS:%d\n",round(0.50 * 100)))
    flush.console()
    # Normalization check: the one the tools make (see normalization_check), so the two agree
    check <- normalization_check(in_las_folder)
    counts <- table(factor(check$by, levels = c("Zref", "header", "ground points", "no ground points")))
    how <- paste0(length(check$files), " files: ", counts[["Zref"]], " by their Zref attribute, ",
                  counts[["header"]], " by their header Min Z, ", counts[["ground points"]],
                  " by their ground points, ", counts[["no ground points"]], " without ground points")
    print(paste0("Normalized: ", switch(check$status,
        yes = paste0("YES (", how, ")"),
        no = paste0("NO (", how, ")"),
        unknown = "Unknown (no class 2 ground points found)",
        mixed = paste0("MIXED - ", mixed_normalization_message(check),
                       ". The tools stop on a mixed folder."))))
    if (length(check$ground_z) > 0) {
        print(paste0("Ground Z Range (sample): ", round(min(check$ground_z), 2), " to ",
                     round(max(check$ground_z), 2)))
    }
    if (check$hag) {
        print("Note: a file has a HeightAboveGround attribute; the tools use Z, not that attribute.")
    }

    # Z range of all points of all files, from the file headers
    print(
        paste0(
            "Z Range: ",
            round(min(ctg@data$Min.Z), 2),
            " to ",
            round(max(ctg@data$Max.Z), 2)
        )
    )
    cat(sprintf("R_PROGRESS:%d\n",round(1.0 * 100)))
    flush.console()
}
#########################################################################################
# tiling: see apply_tiling
dtm_by_tin <- function(in_las_folder, out_folder, cell_size, rprocesses, free_mem, tiling = "auto", skip_existing = FALSE) {

    library(lidR)
    library(terra)
    library(future)
    library(tools)

    if (cell_size < 1.0) { rprocesses =max(1, floor(rprocesses / 2)) }
    on.exit(reset_plan(), add = TRUE)

    ctg <- read_catalog(in_las_folder, filter = '-drop_class 7')
    print("Generate DTM...")
    cat(sprintf("R_PROGRESS:%d\n",round(0.20 * 100)))
    flush.console()
    ctg <- apply_tiling(ctg, tiling, rprocesses, free_mem, paste0(out_folder, "/{*}_TIN_DTM"), skip_existing = skip_existing,
                        bytes_per_point = function(ctg) tin_bytes_per_point(ctg, ground_only = TRUE))
    ctg <- select_tiles(ctg, skip_existing, function(save) paste0(save, ".tif"), res = cell_size)
    since <- Sys.time() - 1
    ctg@output_options$
      drivers$
      SpatRaster$
      param$
      overwrite <- TRUE
    ctg@output_options$drivers$Raster$param$overwrite <- TRUE
    opt_progress(ctg) <- TRUE
    dtm <- catalog_run(ctg, function(ctg) rasterize_terrain_tiles(ctg, cell_size, tin()))
    cat(sprintf("R_PROGRESS:%d\n",round(0.80 * 100)))
    flush.console()
    mosaic_catalog_outputs(ctg,out_folder,"_TIN_DTM.tif","Merged_TIN_DTM.tif",since)
    cat(sprintf("R_PROGRESS:%d\n",round(0.99 * 100)))
    flush.console()
    # reset R multisession back to default
    plan(sequential)
}

#########################################################################################
# tiling: see apply_tiling
dtm_by_knnidw <- function(in_las_folder, out_folder, cell_size, rprocesses, free_mem, tiling = "auto", skip_existing = FALSE) {

    library(lidR)
    library(terra)
    library(future)
    library(tools)

    on.exit(reset_plan(), add = TRUE)

    ctg <- read_catalog(in_las_folder, filter = '-drop_class 7')
    cat(sprintf("R_PROGRESS:%d\n",round(0.20 * 100)))
    flush.console()
    print("Generate DTM...")
    ctg <- apply_tiling(ctg, tiling, rprocesses, free_mem, paste0(out_folder, "/{*}_IDW_DTM"), skip_existing = skip_existing,
                        bytes_per_point = BYTES_PER_POINT_IDW_DTM)
    ctg <- select_tiles(ctg, skip_existing, function(save) paste0(save, ".tif"), res = cell_size)
    since <- Sys.time() - 1
    ctg@output_options$
      drivers$
      SpatRaster$
      param$
      overwrite <- TRUE
    ctg@output_options$drivers$Raster$param$overwrite <- TRUE
    opt_progress(ctg) <- TRUE
    dtm <- catalog_run(ctg, function(ctg) rasterize_terrain_tiles(ctg, cell_size, knnidw()))
    cat(sprintf("R_PROGRESS:%d\n",round(0.80 * 100)))
    flush.console()
    mosaic_catalog_outputs(ctg,out_folder,"_IDW_DTM.tif","Merged_IDW_DTM.tif",since)
    cat(sprintf("R_PROGRESS:%d\n",round(0.99 * 100)))
    flush.console()
    # reset R multisession back to default
    plan(sequential)
}

#########################################################################################
# tiling: see apply_tiling
dtm_by_kriging <- function(in_las_folder, out_folder, cell_size, rprocesses, free_mem, tiling = "auto", skip_existing = FALSE) {

    library(lidR)
    library(terra)
    library(future)
    library(tools)
    if (cell_size < 1.0) { rprocesses = max(1, floor(rprocesses / 2)) }
    on.exit(reset_plan(), add = TRUE)

    ctg <- read_catalog(in_las_folder, filter = '-drop_class 7')
    cat(sprintf("R_PROGRESS:%d\n",round(0.20 * 100)))
    flush.console()
    print("Generate DTM...")
    ctg <- apply_tiling(ctg, tiling, rprocesses, free_mem, paste0(out_folder, "/{*}_K_DTM"), skip_existing = skip_existing)
    ctg <- select_tiles(ctg, skip_existing, function(save) paste0(save, ".tif"), res = cell_size)
    since <- Sys.time() - 1
    ctg@output_options$
      drivers$
      SpatRaster$
      param$
      overwrite <- TRUE
    ctg@output_options$drivers$Raster$param$overwrite <- TRUE
    opt_progress(ctg) <- TRUE
    dtm <- catalog_run(ctg, function(ctg) rasterize_terrain_tiles(ctg, cell_size, kriging()))
    cat(sprintf("R_PROGRESS:%d\n",round(0.80 * 100)))
    flush.console()
    mosaic_catalog_outputs(ctg,out_folder,"_K_DTM.tif","Merged_K_DTM.tif",since)
    print("Generate DTM...Done")
    cat(sprintf("R_PROGRESS:%d\n",round(0.99 * 100)))
    flush.console()
    # reset R multisession back to default
    plan(sequential)


}

#########################################################################################
# Build the .lax spatial index of every LAS/LAZ file in the folder that has none (all of them with
# overwrite), with up to max_workers R processes; see ensure_lax. The other LiDAR tools build
# missing indexes themselves, so this only does it ahead of time. Returns the number of indexes.
lidar_index <- function(in_las_folder, max_workers, overwrite = FALSE)
{
    files <- list.files(in_las_folder, pattern = "\\.la[sz]$", full.names = TRUE, ignore.case = TRUE)
    lax <- paste0(tools::file_path_sans_ext(files), ".lax")
    print(paste0("Found ", length(files), " LiDAR file(s), ", sum(file.exists(lax)), " with a spatial index."))
    cat(sprintf("R_PROGRESS:%d\n", 10))
    flush.console()
    if (overwrite && any(file.exists(lax))) {
        print(paste0("Removing ", sum(file.exists(lax)), " existing spatial index(es) to rebuild them..."))
        file.remove(lax[file.exists(lax)])
    }
    t0 <- Sys.time()
    ok <- ensure_lax(files, max_workers)
    n <- sum(file.exists(lax))
    print(paste0(n, " of ", length(files), " file(s) have a spatial index (",
                 round(as.numeric(Sys.time() - t0, units = "secs"), 1), " s)."))
    if (!ok || n < length(files)) {
        print("Warning! Some spatial indexes could not be built; check that the folder is writable.")
    }
    cat(sprintf("R_PROGRESS:%d\n", 99))
    flush.console()
    invisible(n)
}

#########################################################################################
# Stop before a run when out_folder holds outputs of an earlier run in the other format: names is
# the pattern of the tool's output names without extension, and laz the format this run writes. A
# folder of a.las from one run and a.laz from another is read whole by the next tool, which then
# reads every point twice; nor would skip_existing see the other format's tiles as done.
check_output_format <- function(out_folder, names, laz) {
    other <- if (isTRUE(laz)) "las" else "laz"
    found <- list.files(out_folder, pattern = paste0(names, "\\.", other, "$"), ignore.case = TRUE)
    if (length(found)) {
        stop(out_folder, " already holds ", length(found), " .", other, " output(s) of an earlier run, such as ",
             found[1], ", and this run writes .", if (isTRUE(laz)) "laz" else "las",
             ": the next tool would read both, every point twice. Write to another folder, remove those files, ",
             "or set laz to ", if (isTRUE(laz)) "false" else "true", " to write .", other, " as before.", call. = FALSE)
    }
    invisible(NULL)
}

# Split the LiDAR files of a folder into tiles, written to out_folder as <x>_<y>.laz (or .las), named
# by their lower-left corner, with the plan of tile sizes in tiles.csv (see apply_tiling). Tiles are
# sized as the processing tools size them, so that a tool processing them by file later, with a
# buffer of `buffer` m read from the neighbouring tiles, fits in the free memory: by the data's
# density from 500 m down to 25 m, or tile_size m when it is above 0. The points are copied as
# they are, noise included, and streamed from file to file, so a worker needs little memory and up
# to max_workers are used. The tiles' .lax spatial indexes are built at the end.
lidar_tile <- function(in_las_folder, out_folder, buffer, tile_size, laz, max_workers, free_mem,
                       skip_existing = FALSE) {
    library(lidR)
    library(future)

    on.exit(reset_plan(), add = TRUE)
    if (normalizePath(in_las_folder, mustWork = FALSE) == normalizePath(out_folder, mustWork = FALSE)) {
        stop("The output folder must differ from the input folder, or the tiles would be read as input next time.")
    }
    check_output_format(out_folder, "^-?[0-9.]+_-?[0-9.]+", laz)
    ctg <- read_catalog(in_las_folder)
    cat(sprintf("R_PROGRESS:%d\n", 10))
    flush.console()
    ctg <- apply_tiling(ctg, "tiling", max_workers, free_mem, paste0(out_folder, "/{*}"), buffer = buffer,
                        skip_existing = skip_existing, tile_size = if (tile_size > 0) tile_size else NULL,
                        fit_warning = FALSE, sizing_only = TRUE)
    # Cutting streams the points, so a tile of any size can be cut; only a tool processing the
    # tiles later needs each one to fit
    if (isFALSE(ctg@chunk_options$fits)) {
        print(paste0("Note: the densest tiles hold more points than a tool can process whole, with a ",
                     buffer, " m buffer, in the memory free now. Cutting them is not affected, but a tool ",
                     "processing these tiles later with 'auto' tiling will split them again."))
    }
    # The tiles are cut without a buffer; it only sized them
    opt_chunk_buffer(ctg) <- 0
    opt_laz_compression(ctg) <- isTRUE(laz)
    ext <- if (isTRUE(laz)) ".laz" else ".las"
    # Its workers are started below for streaming, so its tiles aren't split into rounds by memory
    ctg@chunk_options$workers <- NULL
    ctg <- select_tiles(ctg, skip_existing, function(save) paste0(save, ext))
    # Streaming needs about an R session of memory per worker, so more workers than the processing
    # tools would have can cut the tiles, up to one per tile. Streaming uses no lidR threads, so
    # each worker gets one (sized at 1.6 GB each, workers that got the other cores as threads
    # committed more: 3 of 6 threads 8.4 GB, over their share of 11 GB free).
    left <- sum(sapply(ctg@chunk_options$runs, `[[`, "n"))
    workers <- max(1, min(max_workers, left))
    while (workers > 1 && workers * worker_fixed_bytes() > 0.6 * free_mem) workers <- workers - 1
    start_workers(workers, max_workers, threads = 1)
    if (left > 0) print(paste0("Cutting ", left, " tile(s) with ", workers, " worker(s)..."))
    opt_progress(ctg) <- TRUE
    cat(sprintf("R_PROGRESS:%d\n", 20))
    flush.console()
    tile_files <- function() list.files(out_folder, pattern = paste0("^-?[0-9.]+_-?[0-9.]+\\", ext, "$"), full.names = TRUE)
    before <- file.mtime(tile_files())
    names(before) <- tile_files()
    catalog_run(ctg, function(ctg) catalog_retile(ctg))

    cat(sprintf("R_PROGRESS:%d\n", 90))
    flush.console()
    tiles <- tile_files()
    # lidR writes no file for a chunk without points, as where the data doesn't fill its extent:
    # "Cutting 204 tile(s)" and then 100 in the folder looked like lost tiles, though every point
    # was in them
    written <- sum(is.na(before[tiles]) | file.mtime(tiles) > before[tiles])
    if (left > written) {
        print(paste0("Wrote ", written, " tile(s); the other ", left - written,
                     " of the ", left, " held no points, so no file was written for them."))
    }
    print(paste0(out_folder, " has ", length(tiles), " tile(s); building the spatial indexes they lack..."))
    ensure_lax(tiles, max_workers)
    cat(sprintf("R_PROGRESS:%d\n", 99))
    flush.console()
    invisible(length(tiles))
}

#########################################################################################
pd2cellsize <- function(in_las_folder)
{
    library(lidR)
    library(sf)
    library(units)

    # Only the file headers are read, so no R workers are started
    print(
        "Calculate output's raster average cell size from point density..."
    )
    cat(sprintf("R_PROGRESS:%d\n",round(0.20 * 100)))
    flush.console()
    if (
        lidR::is(in_las_folder, "LAS") ||
        lidR::is(in_las_folder, "LAScatalog")
    )
    {
        ctg <- in_las_folder
    }
    else
    {
        ctg <- read_catalog(
            in_las_folder,
            filter = "-drop_class 7"
        )
    }
    cat(sprintf("R_PROGRESS:%d\n",round(0.50 * 100)))
    flush.console()
    crs_info <- sf::st_crs(ctg)

    map_units <- "Unknown"

    if (!is.null(crs_info$ud_unit))
    {
        map_units <- units::deparse_unit(crs_info$ud_unit)
    }

    area_m2 <- as.numeric(sf::st_area(ctg))

    point_density <-sum(ctg@data$Number.of.point.records) / area_m2

    mean_pd <- sqrt(3 / point_density)

    cell_size <- round(
        0.05 * round(mean_pd / 0.05),
        2
    )

    print(
        paste0(
            "Calculated cell size: ",
            cell_size,
            " ",
            map_units
        )
    )
    cat(sprintf("R_PROGRESS:%d\n",round(0.99 * 100)))
    flush.console()
    return(
        list(
            cell_size = cell_size,
            map_units = map_units,
            point_density = point_density
        )
    )
}

#########################################################################################
# tiling: see apply_tiling
chm_dsm_by_tin <- function(in_las_folder, out_folder, cell_size, is_normalized, rprocesses, free_mem, tiling = "auto", skip_existing = FALSE) {
    library(lidR)
    library(terra)
    library(future)
    library(tools)

    on.exit(reset_plan(), add = TRUE)

    ctg <- read_catalog(in_las_folder, filter = '-drop_class 7')
    cat(sprintf("R_PROGRESS:%d\n",round(0.20 * 100)))
    flush.console()
    if (is_normalized) {
        print("Generating CHM using TIN...")
        out_template <- paste0(out_folder, "/{*}_TIN_CHM") }
    else {
        print("Generating DSM using TIN...")
        out_template <- paste0(out_folder, "/{*}_TIN_DSM") }
    ctg <- apply_tiling(ctg, tiling, rprocesses, free_mem, out_template, skip_existing = skip_existing,
                        bytes_per_point = bytes_per_point_dsm_tin(ctg, cell_size))
    ctg <- select_tiles(ctg, skip_existing, function(save) paste0(save, ".tif"), res = cell_size)
    since <- Sys.time() - 1

    ctg@output_options$
      drivers$
      SpatRaster$
      param$
      overwrite <- TRUE
    ctg@output_options$drivers$Raster$param$overwrite <- TRUE
    opt_progress(ctg) <- TRUE
    chm <- catalog_run(ctg, function(ctg) rasterize_canopy_tiles(ctg, cell_size, dsmtin(max_edge = (3 * cell_size)), pkg = "terra"))
    cat(sprintf("R_PROGRESS:%d\n",round(0.80 * 100)))
    flush.console()
    if (is_normalized) {
        mosaic_catalog_outputs(ctg,out_folder,"_TIN_CHM.tif","Merged_TIN_CHM.tif",since)
        print("Generating CHM using TIN...Done")}
    else {
        mosaic_catalog_outputs(ctg,out_folder,"_TIN_DSM.tif","Merged_TIN_DSM.tif",since)
        print("Generating DSM using TIN...Done")}
    cat(sprintf("R_PROGRESS:%d\n",round(0.99 * 100)))
    flush.console()
    # reset R multisession back to default
    plan(sequential)
}

#########################################################################################
# tiling: see apply_tiling
chm_dsm_by_pitfree <- function(in_las_folder, out_folder, cell_size, is_normalized, rprocesses, free_mem, tiling = "auto", skip_existing = FALSE) {

    library(lidR)
    library(terra)
    library(future)
    library(tools)

    on.exit(reset_plan(), add = TRUE)

    ctg <- read_catalog(in_las_folder, filter = '-drop_class 7 -drop_overlap')
    cat(sprintf("R_PROGRESS:%d\n",round(0.2 * 100)))
    flush.console()
    if (is_normalized) {
        print("Generate CHM using Pit-free...")
        out_template <- paste0(out_folder, "/{*}_PitF_CHM") }
    else {
        print("Generate DSM using Pit-free...")
        out_template <- paste0(out_folder, "/{*}_PitF_DSM") }
    ctg <- apply_tiling(ctg, tiling, rprocesses, free_mem, out_template, skip_existing = skip_existing,
                        bytes_per_point = BYTES_PER_POINT_PITFREE)
    ctg <- select_tiles(ctg, skip_existing, function(save) paste0(save, ".tif"), res = cell_size)
    since <- Sys.time() - 1

    ctg@output_options$
      drivers$
      SpatRaster$
      param$
      overwrite <- TRUE
    ctg@output_options$drivers$Raster$param$overwrite <- TRUE
    opt_progress(ctg) <- TRUE
    chm <- catalog_run(ctg, function(ctg) rasterize_canopy_tiles(ctg, cell_size, pitfree(thresholds = c(0, 3, 5, 10, 15, 20), max_edge = c(0, 3 * cell_size), subcircle = (cell_size))))
    cat(sprintf("R_PROGRESS:%d\n",round(0.8 * 100)))
    flush.console()
    if (is_normalized) {
        mosaic_catalog_outputs(ctg,out_folder,"_PitF_CHM.tif","Merged_PitF_CHM.tif",since)
        print("Generate CHM using Pit-free...Done")}
    else {
        mosaic_catalog_outputs(ctg,out_folder,"_PitF_DSM.tif","Merged_PitF_DSM.tif",since)
        print("Generate DSM using Pit-free...Done")}
    cat(sprintf("R_PROGRESS:%d\n",round(0.99 * 100)))
    flush.console()
   # reset R multisession back to default
    plan(sequential)

}

#########################################################################################
# Normalized LiDAR files: heights above the ground in Z. Each file is checked, as a folder can mix
# normalized and raw files, by the first of these that settles it:
#  1. its header lists a Zref attribute: normalized. The Normalize tool keeps the elevations there
#     (lidR's add_lasattribute), so its outputs say so without a point being read;
#  2. its lowest point (header Min Z) is above NOT_NORMALIZED_MIN_Z m: not normalized, as a
#     normalized file has points at the ground, about 0 m. Most raw data is settled here;
#  3. its ground points (class 2) have a mean |Z| under 1 m: normalized. Only the ground points of
#     a 100 m square at the file's centre are read, through its .lax index where it has one, or
#     with fewer than 100 there, every 100th ground point of the file.
# A file without ground points (a tile of a few points past a tile edge, say) is not counted.
NOT_NORMALIZED_MIN_Z <- 100

las_file_normalization <- function(f) {
    h <- rlas::read.lasheader(f)
    extra <- names(h[["Variable Length Records"]][["Extra_Bytes"]][["Extra Bytes Description"]])
    hag <- any(tolower(gsub("[ _]", "", extra)) %in% c("heightaboveground", "hag"))
    if ("Zref" %in% extra) return(list(normalized = TRUE, by = "Zref", ground_z = numeric(0), hag = hag))
    if (h[["Min Z"]] > NOT_NORMALIZED_MIN_Z) {
        return(list(normalized = FALSE, by = "header", ground_z = numeric(0), hag = hag))
    }
    cx <- (h[["Min X"]] + h[["Max X"]]) / 2
    cy <- (h[["Min Y"]] + h[["Max Y"]]) / 2
    read_ground <- function(filter) suppressWarnings(readLAS(f, select = "xyzc", filter = paste("-keep_class 2", filter)))
    ground <- read_ground(sprintf("-inside %.3f %.3f %.3f %.3f", cx - 50, cy - 50, cx + 50, cy + 50))
    if (npoints(ground) < 100) ground <- read_ground("-keep_every_nth 100")
    if (is.empty(ground)) return(list(normalized = NA, by = "no ground points", ground_z = numeric(0), hag = hag))
    list(normalized = mean(abs(ground$Z), na.rm = TRUE) < 1, by = "ground points", ground_z = ground$Z, hag = hag)
}

# The check of every file of a folder (see las_file_normalization): list(status = "yes", "no",
# "mixed" or "unknown" (no file has ground points), files, normalized (per file, NA for unknown),
# by (how each file was settled), ground_z (the ground points read), hag (a file has a
# HeightAboveGround attribute)). LiDAR data info prints it; the tools use detect_normalized.
normalization_check <- function(in_las_folder)
{  library(lidR)

    files <- list.files(in_las_folder, pattern = "\\.la(s|z)$", full.names = TRUE)
    checks <- lapply(files, las_file_normalization)
    normalized <- vapply(checks, function(x) x$normalized, logical(1))
    known <- normalized[!is.na(normalized)]
    status <- if (length(known) == 0) "unknown" else if (all(known)) "yes" else if (!any(known)) "no" else "mixed"
    list(status = status, files = files, normalized = normalized,
         by = vapply(checks, function(x) x$by, character(1)),
         ground_z = unlist(lapply(checks, function(x) x$ground_z)),
         hag = any(vapply(checks, function(x) x$hag, logical(1))))
}

# The files of a mixed folder, for a message: those that are not normalized, the first 10 named
mixed_normalization_message <- function(check) {
    raw <- basename(check$files[which(!check$normalized)])
    paste0(length(raw), " of ", sum(!is.na(check$normalized)), " files with ground points are not normalized: ",
           paste(head(raw, 10), collapse = ", "), if (length(raw) > 10) ", ..." else "")
}

# Whether the LiDAR data is normalized (see normalization_check). Data without ground points is
# taken as not normalized; a folder that mixes normalized and raw files stops the tool, as its
# rasters would mix heights and elevations.
detect_normalized <- function(in_las_folder) {
    check <- normalization_check(in_las_folder)
    if (check$status == "mixed") {
        stop("The LiDAR folder mixes normalized and not normalized files: ", mixed_normalization_message(check),
             ". Put them in separate folders, or normalize them all first.", call. = FALSE)
    }
    check$status == "yes"
}
#############################################################
# Merge rasters of one grid into out_file: gdalbuildvrt lists them in a VRT, which takes seconds,
# and gdal_translate writes the merged file from it in one pass, compressed. terra::mosaic() wrote
# the whole merge to a temporary file and then copied it to out_file, on one core: 144 tiles of
# 2000 x 2000 cells took 155-237 s that way, 6-9 s with terra::writeRaster() from the VRT, which
# passes every cell through R, and 3-5 s with gdal_translate (12 and 14 min with mosaic() for 2392
# hummock/hollow tiles of 0.1 m on another machine). Where rasters overlap, the first file's cells
# are kept, as mosaic(fun = "first") did: a VRT draws its later sources over the earlier, so they
# are listed in reverse. NA cells don't cover other rasters'. type is a GDAL data type for the
# merged file (as "Int16"), or NULL for the rasters' own; an integer type marks NA as its lowest
# value, as NaN, the float rasters' NA, has no integer value.
merge_rasters <- function(files, out_file, type = NULL) {
    vrt_file <- tempfile(fileext = ".vrt")
    on.exit(unlink(vrt_file))
    nodata <- if (!is.null(type) && grepl("Int", type)) {
        c(Int8 = "-128", Int16 = "-32768", Int32 = "-2147483648", UInt16 = "65535", UInt32 = "4294967295")[[type]]
    }
    sf::gdal_utils("buildvrt", rev(normalizePath(files)), vrt_file,
                   options = if (is.null(nodata)) character(0) else c("-vrtnodata", nodata))
    gtiff <- c("COMPRESS=DEFLATE", "TILED=YES", "BIGTIFF=IF_SAFER", "NUM_THREADS=ALL_CPUS")
    if (file.exists(out_file)) unlink(out_file)
    sf::gdal_utils("translate", vrt_file, out_file,
                   options = c(if (!is.null(type)) c("-ot", type), as.vector(rbind("-co", gtiff))),
                   config_options = c(GDAL_CACHEMAX = "1024"))
    invisible(out_file)
}

# Merge the rasters a catalog run wrote into merged_name. Processed by file, they are named after
# the input files; split into chunks (see apply_tiling), they are named by lower-left corner, so
# the corner-named files written since `since` are merged, leaving out those of earlier runs.
mosaic_catalog_outputs <- function(
    ctg,
    out_folder,
    suffix,
    merged_name,
    since = NULL
)
{
    if (opt_chunk_size(ctg) == 0)
    {
        files <- file.path(
            out_folder,
            paste0(
                tools::file_path_sans_ext(
                    basename(ctg@data$filename)
                ),
                suffix
            )
        )
    }
    else
    {
        files <- list.files(
            out_folder,
            pattern = paste0("^-?[0-9.]+_-?[0-9.]+", gsub(".", "\\.", suffix, fixed = TRUE), "$"),
            full.names = TRUE
        )
        if (!is.null(since)) files <- files[file.mtime(files) >= since]
        files <- union(files, ctg@chunk_options$kept_outputs)
    }

    files <- files[file.exists(files)]

    print(files)

    if (length(files) > 1)
    {
        merge_rasters(files, file.path(out_folder, merged_name))

        print(
            paste0(
                "Created merged raster: ",
                merged_name
            )
        )
    }
}
################################################################################################
# A raster (one layer, e.g. a DTM) smoothed by the Smooth_by ("mean" or "median") of a circular
# window of radius map units; the hummock/hollow tool smooths its DTM with it, as
# beratools.modules.raster2products.algo_raster_smoothing.smooth_raster does in Python for the normalized DTM tool.
# Cells with no value are left out of the window, and so are cells beyond the raster's edges: near
# an edge the window holds only the real neighbours. Cells with no value stay without one.
# The window is the cells whose centres lie within radius of the centre cell: a true circle on
# cells that aren't square, which terra's focalMat "circle" isn't (it measures rows in steps of
# the cell width too). radius / cell size is rounded down, which lost a ring when the cell size is
# stored rounded (a 3 m window on 0.25 m cells of a DTM in feet came to 5.9999998 cells), so a
# millionth is added to the radius (RADIUS_SLACK in beratools.utility.spatial_common).
smooth_raster <- function(x, radius, Smooth_by) {
    reach <- radius * (1 + 1e-6)
    rx <- terra::res(x)[1]
    ry <- terra::res(x)[2]
    nx <- floor(reach / rx)
    ny <- floor(reach / ry)
    # rows are y, columns x; an odd number of each, the centre cell in the middle
    dx <- matrix((-nx:nx) * rx, nrow = 2 * ny + 1, ncol = 2 * nx + 1, byrow = TRUE)
    dy <- matrix((-ny:ny) * ry, nrow = 2 * ny + 1, ncol = 2 * nx + 1)
    w <- ifelse(sqrt(dx^2 + dy^2) <= reach, 1, NA)
    terra::focal(x, w = w, fun = Smooth_by, na.policy = "omit", na.rm = TRUE, fillvalue = NA, expand = FALSE)
}

################################################################################################
# tiling: see apply_tiling
hh_function <- function(in_las_folder,out_folder, cell_size, Smooth_by, Min_ws, lawn_range, rprocesses, free_mem, tiling = "auto", skip_existing = FALSE) {

    library(lidR)
    library(terra)
    library(sf)
    library(future)

    on.exit(reset_plan(), add = TRUE)

    print('Generating Hummock/ Hollow Raster ...')
    ctg <- read_catalog(in_las_folder, select = 'xyzc', filter = '-drop_class 7')
    cat(sprintf("R_PROGRESS:%d\n",round(0.2 * 100)))
    flush.console()
    HH_raster <- function(chunk, radius, cell_size, lawn_range, Smooth_by)
    {
        if (inherits(chunk, "LAS")) {
            las <- chunk
        } else {
                las <- readLAS(chunk)}
        if (is.empty(las)) return(NULL)

        las_1 <- filter_poi(las, buffer == 0)
        # A tile whose points don't span an area can't give a hull or a DTM (see spans_area)
        ground <- las$Classification %in% c(2L, 9L)
        if (!spans_area(las_1$X, las_1$Y) || !spans_area(las$X[ground], las$Y[ground])) {
            warning("Left out ", chunk_files(chunk), ": its points don't span an ",
                    "area, so no hummock/hollow raster can be made there.", call. = FALSE)
            return(NULL)
        }
        hull <- st_convex_hull(las_1)

        # convert to SpatialPolygons
        bbox <- vect(hull)

        #las to DTM
        dtm <- rasterize_terrain(las, res = cell_size, algorithm = tin())

        sdtm <- smooth_raster(dtm, radius, Smooth_by)
        ndtm <- (sdtm - dtm)
        positive <- abs(lawn_range)
        negative <- positive * -1

        HH <- ifel(ndtm < negative, 1, ifel(ndtm > positive, -1, 0))

        cont_hh <- (crop(ndtm, ext(bbox))) * -1
        hh <- crop(HH, ext(bbox))

        return(list(cont_hh, hh, radius, Smooth_by))
    }

    MultiWrite = function(output_list, file) {
        chh = output_list[[1]]
        hh = output_list[[2]]
        radius = output_list[[3]]
        Smooth_by = output_list[[4]]
        base_name <- basename(file)
        path1 <- file.path(dirname(file),paste0("CHH_", base_name, ".tif"))
        path2 <- file.path(dirname(file),paste0("HH_", base_name, ".tif"))
        # Each file is written under a .partial name and renamed when complete (see write_whole;
        # this runs in the R workers, which don't have the functions of this script)
        for (out in list(list(chh, path1), list(hh, path2))) {
            part <- sub("\\.tif$", ".partial.tif", out[[2]])
            terra::writeRaster(out[[1]], part, overwrite = TRUE)
            if (file.exists(out[[2]])) unlink(out[[2]])
            if (!file.rename(part, out[[2]])) stop("Could not rename ", part, call. = FALSE)
        }
    }

    MultiWriteDriver = list(
      write = MultiWrite,
      extension = "",
      object = "output_list",
      path = "file",
      param = list())

    ctg@output_options$drivers$list <- MultiWriteDriver

    opt_chunk_alignment(ctg) <- c(0, 0)
    ctg <- apply_tiling(ctg, tiling, rprocesses, free_mem, paste0(out_folder, "/{*}_", Smooth_by, "_", Min_ws, "m"),
                        skip_existing = skip_existing,
                        bytes_per_point = function(ctg) tin_bytes_per_point(ctg))
    ctg <- select_tiles(ctg, skip_existing, function(save)
        file.path(dirname(save), paste0(c("CHH_", "HH_"), basename(save), ".tif")))
    ctg@output_options$
      drivers$
      SpatRaster$
      param$
      overwrite <- TRUE
    opt_stop_early(ctg) <- TRUE
    cat(sprintf("R_PROGRESS:%d\n",round(0.8 * 100)))
    flush.console()
    # Min_ws is the diameter of the circular moving window; smooth_raster() takes its radius
    since <- Sys.time() - 1
    out <- catalog_run(ctg, function(ctg) catalog_apply(ctg, HH_raster, radius = Min_ws / 2, cell_size = cell_size, lawn_range = lawn_range, Smooth_by = Smooth_by))
    # Merge only this run's tiles, as an earlier run with another tiling leaves differently named ones
    chh_files <- list.files(
        out_folder,
        pattern = "^CHH_.*\\.tif$",
        full.names = TRUE
    )
    chh_files <- chh_files[file.mtime(chh_files) >= since]
    # and the tiles a resumed run skipped
    kept <- ctg@chunk_options$kept_outputs
    chh_files <- union(chh_files, kept[startsWith(basename(kept), "CHH_")])

    hh_files <- list.files(
        out_folder,
        pattern = "^HH_.*\\.tif$",
        full.names = TRUE
    )
    hh_files <- hh_files[file.mtime(hh_files) >= since]
    hh_files <- union(hh_files, kept[startsWith(basename(kept), "HH_")])

    print("Merging the tiles...")
    merge_rasters(chh_files, file.path(out_folder, paste0("Merged_CHH_", Smooth_by, "_", Min_ws, "m.tif")))
    # HH is -1, 0 or 1: Int16 is half the size of the tiles' float, and every GIS reads it
    merge_rasters(hh_files, file.path(out_folder, paste0("Merged_HH_", Smooth_by, "_", Min_ws, "m.tif")), type = "Int16")
    cat(sprintf("R_PROGRESS:%d\n",round(0.99 * 100)))
    flush.console()
    # reset R multisession back to default
    print('Generating Hummock/ Hollow Raster ...Done')
    plan(sequential)

}

###########################################################################

# Cells of a LAStools .lax spatial index as a data frame of xmin, ymin, w, h and pts. The index
# is a quadtree whose cells were merged until each holds enough points, and it stores each
# cell's point count, so no points are read. File layout (LAStools lasindex.cpp, lasquadtree.cpp,
# lasinterval.cpp): "LASX" version, "LASS" type, "LASQ" version levels level_index
# implicit_levels min_x max_x min_y max_y (F32), "LASV" version number_cells, then per cell:
# cell_index number_intervals number_points, followed by number_intervals start/end pairs.
read_lax_cells <- function(lax_file) {
    con <- rawConnection(readBin(lax_file, "raw", file.size(lax_file)))
    on.exit(close(con))
    u32 <- function(n = 1) readBin(con, "integer", n, size = 4, endian = "little")
    f32 <- function(n = 1) readBin(con, "numeric", n, size = 4, endian = "little")
    sig <- function(s) {
        if (rawToChar(readBin(con, "raw", 4)) != s) stop("Not a LAStools spatial index: ", lax_file)
    }
    sig("LASX"); u32()
    sig("LASS"); u32()
    sig("LASQ"); u32(4)
    bb <- f32(4)
    sig("LASV"); u32()
    n_cells <- u32()
    idx <- pts <- numeric(n_cells)
    for (k in seq_len(n_cells)) {
        v <- u32(3)
        idx[k] <- v[1]
        pts[k] <- v[3]
        u32(2 * v[2])  # skip the cell's point intervals
    }

    # A cell index is the first index of its level plus its index within the level, whose base-4
    # digits pick the child at each level from the root: bit 1 the upper x half, bit 2 the upper y
    level_offset <- cumsum(c(0, 4^(0:22)))
    lvl <- findInterval(idx, level_offset) - 1
    li <- idx - level_offset[lvl + 1]
    x0 <- rep(bb[1], n_cells)
    y0 <- rep(bb[3], n_cells)
    w <- rep(bb[2] - bb[1], n_cells)
    h <- rep(bb[4] - bb[3], n_cells)
    for (l in seq_len(max(lvl, 0))) {
        on <- lvl >= l
        digit <- (li[on] %/% 4^(lvl[on] - l)) %% 4
        w[on] <- w[on] / 2
        h[on] <- h[on] / 2
        x0[on] <- x0[on] + (digit %% 2) * w[on]
        y0[on] <- y0[on] + (digit %/% 2) * h[on]
    }
    data.frame(xmin = x0, ymin = y0, w = w, h = h, pts = pts)
}

# Cells of the .lax spatial index of the LiDAR file f (see read_lax_cells). An index that can't be
# read is built again: on one machine a single file's .lax was not a LAStools index, and as one
# file's error stopped the density grid of all 2392 files, the run sized its tiles by each file's
# average density, with most files "too large" and rounds of down to 7 workers. If building fails
# too, the file is one cell of its header's extent and point count, as if its points were spread
# evenly over it.
lax_cells <- function(f) {
    lax <- paste0(tools::file_path_sans_ext(f), ".lax")
    tryCatch(read_lax_cells(lax), error = function(e) {
        print(paste0("Warning! Could not read the spatial index of ", basename(f), " (",
                     conditionMessage(e), "); building it again..."))
        unlink(lax)
        tryCatch({
            rlas::writelax(f)
            read_lax_cells(lax)
        }, error = function(e) {
            print(paste0("Warning! Could not build the spatial index of ", basename(f), " (",
                         conditionMessage(e), "); its points are taken to be spread evenly over it."))
            h <- rlas::read.lasheader(f)
            data.frame(xmin = h[["Min X"]], ymin = h[["Min Y"]], w = h[["Max X"]] - h[["Min X"]],
                       h = h[["Max Y"]] - h[["Min Y"]], pts = as.numeric(h[["Number of point records"]]))
        })
    })
}

# Build a .lax spatial index next to each file that has none, at the cost of reading the file
# once. LASlib then reads only the indexed area for a tile's buffer from a neighbouring file, or a
# chunk of a large file, instead of the whole file: measured ~30% faster reading on a folder of
# tiles and 6-12x on 200 m chunks of a 20 GB file. Memory use is unchanged. Returns FALSE after a
# warning if an index could not be written (e.g. a read-only folder); reading then still works.
# Building decompresses every point of a LAZ file at ~2.3 million points/s on one core (~80 min
# for 11.5 billion points), so several files are indexed at once, one per R process: 8 processes
# built the indexes of 16 cached LAZ files 4.7x faster than one, using 1.4 GB. The count is not
# cut to what a single read of the disk suggests it can feed: on one hard disk 6 processes so
# chosen took 28 min for 118 GB of LAZ and 19 took 24 min, as more reads queued at once read it
# faster. It is at most 8, max_workers, the CPU cores less one, and one per ~200 MB of files, as
# a process takes a second or two to start.
ensure_lax <- function(files, max_workers = 8) {
    missing <- files[!file.exists(paste0(tools::file_path_sans_ext(files), ".lax"))]
    if (length(missing) == 0) return(invisible(TRUE))
    workers <- min(8, max_workers, max(1, parallel::detectCores() - 1), length(missing),
                   max(1, floor(sum(file.size(missing)) / 200e6)))
    print(paste0("Building the spatial index (.lax) of ", length(missing), " of ", length(files),
                 " file(s) that have none, with ", workers, " process(es)..."))
    cl <- NULL
    ok <- tryCatch({
        if (workers == 1) {
            for (f in missing) rlas::writelax(f)
        } else {
            cl <- parallel::makePSOCKcluster(workers)
            # largest first, so a big file doesn't start last and keep the others waiting
            missing <- missing[order(-file.size(missing))]
            parallel::parLapplyLB(cl, missing, function(f) rlas::writelax(f))
        }
        TRUE
    }, error = function(e) {
        print(paste0("Warning! Could not build a spatial index (", conditionMessage(e),
                     "); reading the LiDAR data without it is slower."))
        FALSE
    }, finally = if (!is.null(cl)) parallel::stopCluster(cl))
    invisible(ok)
}

# Point counts on a grid of `cell` m covering the given files, from their .lax spatial indexes
# (built if missing). A count from an index cell larger than a grid cell is spread evenly over the
# grid cells it covers. Returned as a 2D cumulative sum, padded with a leading row and column of
# zeros, for window_max().
point_count_grid <- function(files, cell) {
    ensure_lax(files)
    cells <- do.call(rbind, lapply(files, lax_cells))

    # Split each index cell into sub-squares no larger than a grid cell
    mx <- pmax(1, ceiling(cells$w / cell))
    my <- pmax(1, ceiling(cells$h / cell))
    k <- rep(seq_len(nrow(cells)), mx * my)
    sub <- sequence(mx * my) - 1
    x <- cells$xmin[k] + (sub %% mx[k] + 0.5) * cells$w[k] / mx[k]
    y <- cells$ymin[k] + (sub %/% mx[k] + 0.5) * cells$h[k] / my[k]
    n <- cells$pts[k] / (mx[k] * my[k])

    xmin <- floor(min(cells$xmin) / cell) * cell
    ymin <- floor(min(cells$ymin) / cell) * cell
    nc <- ceiling((max(cells$xmin + cells$w) - xmin) / cell) + 1
    nr <- ceiling((max(cells$ymin + cells$h) - ymin) / cell) + 1
    pos <- floor((x - xmin) / cell) * nr + floor((y - ymin) / cell) + 1
    counts <- matrix(0, nr, nc)
    agg <- rowsum(n, pos)
    counts[as.integer(rownames(agg))] <- agg[, 1]

    s <- matrix(0, nr + 1, nc + 1)
    s[-1, -1] <- counts
    for (i in seq_len(nr) + 1) s[i, ] <- s[i, ] + s[i - 1, ]
    for (j in seq_len(nc) + 1) s[, j] <- s[, j] + s[, j - 1]
    # rows are y and columns x, from the corner xmin, ymin
    attr(s, "xmin") <- xmin
    attr(s, "ymin") <- ymin
    attr(s, "cell") <- cell
    s
}

# Tile sizes (m) of a tiled run, largest first. Each divides the 500 m blocks the data is split
# into, so each block can have its own size: the largest whose densest tile fits in memory. 50 and
# 25 m are for very dense data, such as M350 drone scans, whose densest 100 m tiles with a 20 m
# buffer didn't fit in 11.6 GB for ground classification; they read far more buffer (see
# lidar_density_tiling.md), so the planner takes them only where nothing larger fits.
TILE_SIZES <- c(500, 250, 125, 100, 50, 25)
TILE_BLOCK <- 500

# A tile is left out where it overlaps every file's extent by EDGE_TOLERANCE m or less: a file
# whose points reach a hair past a tile edge (as coordinates stored with an offset that can't hold
# the edge exactly, 0.04 mm past it in one file) made a tile of those few points alone. Its points
# were all on the edge, so its raster outputs were empty slivers two cells wide, its point outputs
# files of a few points, and a normalized folder whose first file was one was taken as not
# normalized. Those points are in the buffer of the tile beside it, so a raster loses nothing; a
# point output (ground classification, normalization) leaves them out.
EDGE_TOLERANCE <- 0.01

# Which rectangles xmin, ymin, xmax, ymax overlap no file's extent by more than EDGE_TOLERANCE in
# both x and y. extents: the catalog's Min.X, Max.X, Min.Y and Max.Y, one row per file.
edge_only <- function(xmin, ymin, xmax, ymax, extents) {
    vapply(seq_along(xmin), function(i) {
        ox <- pmin(xmax[i], extents$Max.X) - pmax(xmin[i], extents$Min.X)
        oy <- pmin(ymax[i], extents$Max.Y) - pmax(ymin[i], extents$Min.Y)
        !any(ox > EDGE_TOLERANCE & oy > EDGE_TOLERANCE)
    }, logical(1))
}

# The tiles of `size` m (aligned at 0, 0) over point_count_grid()'s grid g, as a data frame of
# their corner x and y, their block's corner bx and by, the points they read with their buffer
# (pts) and the points in the tile itself (own). Points are taken as spread evenly within a grid
# cell, so a cell the area covers in part counts in part: counting whole cells made a 100 m tile
# with a 20 m buffer (140 m) count as up to 200 m, twice its area.
tile_points <- function(g, size, buffer) {
    cell <- attr(g, "cell")
    x0 <- attr(g, "xmin")
    y0 <- attr(g, "ymin")
    nr <- nrow(g) - 1
    nc <- ncol(g) - 1
    t <- expand.grid(x = seq(floor(x0 / size) * size, x0 + nc * cell, by = size),
                     y = seq(floor(y0 / size) * size, y0 + nr * cell, by = size))
    count <- function(margin) grid_rect_points(g, t$x - margin, t$y - margin, t$x + size + margin, t$y + size + margin)
    t$pts <- count(buffer)
    t$own <- count(0)
    extents <- attr(g, "extents")
    if (!is.null(extents)) t$own[edge_only(t$x, t$y, t$x + size, t$y + size, extents)] <- 0
    t$bx <- floor(t$x / TILE_BLOCK) * TILE_BLOCK
    t$by <- floor(t$y / TILE_BLOCK) * TILE_BLOCK
    t
}

# Points in the rectangles x1, y1, x2, y2 from point_count_grid()'s grid g (see tile_points)
grid_rect_points <- function(g, x1, y1, x2, y2) {
    cell <- attr(g, "cell")
    x0 <- attr(g, "xmin")
    y0 <- attr(g, "ymin")
    nr <- nrow(g) - 1
    nc <- ncol(g) - 1
    # Points below and left of x, y: the cumulative grid interpolated between cell corners
    below <- function(x, y) {
        u <- pmin(nc, pmax(0, (x - x0) / cell))
        v <- pmin(nr, pmax(0, (y - y0) / cell))
        j <- pmin(floor(u), nc - 1)
        i <- pmin(floor(v), nr - 1)
        fu <- u - j
        fv <- v - i
        (1 - fv) * ((1 - fu) * g[cbind(i + 1, j + 1)] + fu * g[cbind(i + 1, j + 2)]) +
            fv * ((1 - fu) * g[cbind(i + 2, j + 1)] + fu * g[cbind(i + 2, j + 2)])
    }
    below(x2, y2) - below(x1, y2) - below(x2, y1) + below(x1, y1)
}

# Largest point count in any k x k window of cells, from point_count_grid()'s cumulative sum.
# Every chunk position is covered, so this bounds the densest chunk whatever its alignment.
window_max <- function(s, k) {
    a <- min(k, nrow(s) - 1)
    b <- min(k, ncol(s) - 1)
    i <- seq_len(nrow(s) - a)
    j <- seq_len(ncol(s) - b)
    max(s[i + a, j + b] - s[i, j + b] - s[i + a, j] + s[i, j])
}

# Memory of one worker, measured with CSF on 240 m and 140 m windows of a 622 points/m2 file:
# ~200 bytes per point read, classified and written, plus ~1.3 GB fixed (an R worker with lidR
# loaded, ~0.7 GB, and ~0.6 GB per tile). A 200 m tile of a denser area (34.9 million points with
# its buffer, CSF with a 1.5 m cloth) then ran out of a 9.2 GB limit and fit in 11 GB, ~230-290
# bytes per point, so 260 is used. 60% of the free memory is shared between the workers.
# Each tool passes its own figure to apply_tiling. The ones below were measured as the peak
# private (committed) memory, which the tool's memory limit counts, of each tool's function run on
# 150 m and 250 m windows (13.9 and 35.7 million points, 572-620 points/m2, all first returns, 50%
# ground) of the same data, the difference between the two giving the bytes per point. CSF
# (224 bytes per point there), IDW normalization (226) and kriging (not measured) use this default.
BYTES_PER_POINT <- 260
# The tools that triangulate the ground points (TIN DTM, TIN normalization, hummock/hollow) need
# more, and more with more ground: a TIN DTM of a 560 m window with 20.1 million points, 91% of
# them ground, peaked at 13.3 GB in one R session (1 GB of it before reading the points) at 0.1 m
# and 12.2 GB at 0.5 m cells, so it grows with the points triangulated, not the cells: ~125 bytes
# per point read and ~540 per ground point. A tile's ground points aren't known before reading it,
# so all are taken as ground. With 50% ground the TIN DTM took 231, normalization 352 and
# hummock/hollow 309 bytes per point.
BYTES_PER_POINT_TIN <- 670
TIN_BYTES_PER_POINT_READ <- 125
TIN_BYTES_PER_GROUND_POINT <- 540

# The bytes per point a TIN tool needs (see BYTES_PER_POINT_TIN) for the catalog's ground share,
# sampled before planning instead of taking every point as ground: TIN normalization of files of
# ~20 million points with their buffers peaked at ~6 GB per worker (~250 bytes per point), but was
# sized at 670, so 7 workers ran where ~16 fit. The ground share (classes 2 and 9) is read from a
# 20 m square at the centre of up to `n` files spread over the catalog, through their .lax indexes
# (so only those points are read, even over a network), and the largest share is used, with a
# 25% margin, as files differ: ~125 bytes per point read and ~540 per ground point. ground_only is
# for a tool that reads only the ground points (the TIN DTM): ~665 per ground point. Never more
# than BYTES_PER_POINT_TIN; that, when no ground can be sampled. Call it after the files' .lax
# indexes exist (apply_tiling calls a function given as bytes_per_point after building them).
tin_bytes_per_point <- function(ctg, ground_only = FALSE, n = 20) {
    d <- ctg@data
    idx <- unique(round(seq(1, nrow(d), length.out = min(n, nrow(d)))))
    # a file's share from five 20 m squares (its centre and the centres of its quarters): a tile
    # holds a file, so it is the file's share that sizes a worker, and one small square varies
    # far more (one of the sample tiles' squares was 53% ground, the tiles 25-38%)
    shares <- vapply(idx, function(i) {
        fx <- d$Min.X[i] + (d$Max.X[i] - d$Min.X[i]) * c(0.5, 0.25, 0.75, 0.25, 0.75)
        fy <- d$Min.Y[i] + (d$Max.Y[i] - d$Min.Y[i]) * c(0.5, 0.25, 0.25, 0.75, 0.75)
        squares <- paste(sprintf("-inside %.3f %.3f %.3f %.3f", fx - 10, fy - 10, fx + 10, fy + 10))
        cls <- unlist(lapply(squares, function(sq) {
            las <- tryCatch(suppressWarnings(readLAS(d$filename[i], select = "c", filter = paste("-drop_class 7", sq))),
                            error = function(e) NULL)
            if (is.null(las)) integer(0) else las$Classification
        }))
        if (length(cls) < 100) return(NA_real_)
        mean(cls %in% c(2L, 9L))
    }, numeric(1))
    shares <- shares[!is.na(shares)]
    if (length(shares) == 0 || max(shares) == 0) {
        print(paste0("Could not sample the ground points' share, so every point is taken as ground (",
                     BYTES_PER_POINT_TIN, " bytes per point)."))
        return(BYTES_PER_POINT_TIN)
    }
    g <- max(shares)
    bytes <- 1.25 * (if (ground_only) (TIN_BYTES_PER_POINT_READ + TIN_BYTES_PER_GROUND_POINT) * g
                     else TIN_BYTES_PER_POINT_READ + TIN_BYTES_PER_GROUND_POINT * g)
    bytes <- round(min(BYTES_PER_POINT_TIN, max(bytes, 100)))
    print(paste0("Ground points are up to ", round(100 * g), " percent of the points sampled from ", length(shares),
                 " file(s), so the memory is sized at ", bytes, " bytes per point (", BYTES_PER_POINT_TIN,
                 " if every point were ground)."))
    bytes
}
# Pit-free DSM/CHM: 796 bytes per point, at 0.25 m and 0.1 m cells alike. It triangulates the first
# returns (all the points there) after lidR's subcircle replaces each by 8.
BYTES_PER_POINT_PITFREE <- 850
# IDW DTM: 76 bytes per point; it reads only the ground points (50% there), so all are taken as
# ground.
BYTES_PER_POINT_IDW_DTM <- 160
# TIN DSM/CHM: ~100 bytes per point (102 at 0.25 m cells) plus ~410 per raster cell (168 per point
# at 0.1 m cells): its cells can outnumber the points, so it depends on the cell size; see
# bytes_per_point_dsm_tin.
DSM_TIN_BYTES_PER_POINT <- 120
DSM_TIN_BYTES_PER_CELL <- 450
# An R worker with lidR, sf and terra loaded commits ~1.1 GB with one OpenMP thread, and up to
# ~0.55 GB more per tile beyond its points; each further thread adds ~0.21 GB (see start_workers).
WORKER_FIXED_BYTES <- 1.6e9
WORKER_THREAD_BYTES <- 0.21e9
# Starting a worker (an R session loading lidR) takes seconds, so each extra worker needs this
# much data to pay off: 7 small test tiles ran in ~100 s with 1 worker and ~180 s with 5
MIN_POINTS_PER_WORKER <- 20e6

# The fixed memory of a worker with `threads` lidR threads
worker_fixed_bytes <- function(threads = 1) {
    WORKER_FIXED_BYTES + WORKER_THREAD_BYTES * (threads - 1)
}

# Points one worker can hold when `workers` share the free memory (0 or less if none), at
# bytes_per_point for the tool's algorithm. A worker is counted with one thread: the tiles are
# planned to fit first, and a worker gets more threads only from the memory its tiles leave (see
# worker_threads_for). Counted with its share of the cores as threads, one worker on 20 cores
# had 19 threads (3.8 GB more): with 8.7 GB free nothing fit, so a ground classification ran on one core
# with every tile "too large", though CSF uses one thread.
points_per_worker <- function(free_mem, workers, bytes_per_point = BYTES_PER_POINT) {
    (0.6 * free_mem / workers - worker_fixed_bytes()) / bytes_per_point
}

# points_per_worker() for 1 to max_workers workers
worker_budgets <- function(free_mem, max_workers, bytes_per_point = BYTES_PER_POINT) {
    vapply(seq_len(max(1, max_workers)), function(w) points_per_worker(free_mem, w, bytes_per_point), numeric(1))
}

# The lidR threads each of `workers` workers gets: its share of the cores (see worker_threads),
# but no more than the memory its share of the free memory leaves after its fixed memory and its
# largest tile of pts points (buffer included) allows, at least one: a tile too large for the
# share gives one thread.
worker_threads_for <- function(workers, max_workers, free_mem, pts, bytes_per_point = BYTES_PER_POINT) {
    spare <- 0.6 * free_mem / max(1, workers) - worker_fixed_bytes() - pts * bytes_per_point
    min(worker_threads(workers, max_workers), 1L + as.integer(floor(max(0, spare) / WORKER_THREAD_BYTES)))
}

# The most workers whose share of the free memory holds a chunk (a file or tile) of each of pts
# points, from worker_budgets(); 0 for a chunk too large for even one worker
workers_for <- function(pts, budgets) {
    findInterval(-pts, -rev(cummax(rev(budgets))))
}

# A run's chunks need not all fit the same number of workers: one dense file or tile would
# otherwise set the workers for all the data (6 of 60 for one file of ~20 million points among
# 2393 smaller ones). The chunks that don't fit the run's workers are processed in later rounds
# with fewer workers, each with a larger share of the memory. The workers of a round are rounded
# down to levels each 1/WORKER_LEVEL_RATIO of the one above, so a run has a few rounds at most,
# each at least 80% of the workers its chunks allow.
WORKER_LEVEL_RATIO <- 1.25

# The round (its workers) of chunks that fit `need` workers (see workers_for) in a run of `workers`
# workers; 0 for a chunk too large for one worker
worker_level <- function(need, workers) {
    workers <- max(1, workers)
    levels <- sort(unique(pmax(1, floor(workers / WORKER_LEVEL_RATIO^(0:ceiling(log(workers, WORKER_LEVEL_RATIO)))))))
    i <- findInterval(pmin(need, workers), levels)
    ifelse(i == 0, 0, levels[pmax(i, 1)])
}

# The workers a round of n chunks at level `level` starts: no more than its chunks, unless fewer
# workers would each have less memory (budgets from worker_budgets)
round_workers <- function(level, n, budgets = NULL) {
    w <- max(1, min(level, n))
    if (!is.null(budgets) && level <= length(budgets) && budgets[w] < budgets[level]) w <- level
    w
}

# Estimated time of processing chunks of pts points (buffers included), each fitting need workers,
# in a run of `workers` workers, as points per worker: each round shares its points between its
# workers, and takes no less than its largest chunk
rounds_cost <- function(pts, need, workers) {
    level <- pmax(1, worker_level(need, workers))
    rounds <- split(pts, level)
    sum(mapply(function(p, l) max(sum(p) / min(l, length(p)), max(p)), rounds, as.numeric(names(rounds))))
}

# The run's workers for chunks (files or tiles) of pts points that each fit need workers (see
# workers_for), up to max_workers: those with the least estimated time (see rounds_cost), the most
# of them when several tie, then no more than the chunks fit. Returns list(workers, cost).
best_workers <- function(pts, need, max_workers) {
    costs <- vapply(seq_len(max(1, min(max_workers, length(pts)))), function(w) rounds_cost(pts, need, w), numeric(1))
    workers <- max(which(costs <= min(costs) * (1 + 1e-9)))
    list(workers = max(worker_level(need, workers)), cost = costs[workers])
}

# Processing by file keeps the input file names, so it is used unless tiling is estimated to
# take less than 1/BY_FILE_COST_RATIO of its time (see rounds_cost)
BY_FILE_COST_RATIO <- 1.25

# The TIN DSM/CHM's bytes per point at cell_size (m), for the catalog's average density: its
# raster cells per point add to it
bytes_per_point_dsm_tin <- function(ctg, cell_size) {
    d <- ctg@data
    density <- sum(d$Number.of.point.records) / sum((d$Max.X - d$Min.X) * (d$Max.Y - d$Min.Y))
    DSM_TIN_BYTES_PER_POINT + DSM_TIN_BYTES_PER_CELL / max(density * cell_size^2, 1e-6)
}

# The points of the largest chunk (file or tile, buffer included) of pts that the run's `workers`
# process, from each chunk's need (see workers_for); the chunks that need fewer are processed
# later in rounds of their own (see catalog_run), those too large for one worker in the last.
largest_chunk <- function(pts, need, workers) {
    first <- pmax(need, 1) >= workers
    if (!any(first)) return(Inf)
    max(pts[first])
}

# Workers and tiles for a catalog. tiling is as in apply_tiling: "auto" processes by file when
# every file fits in a worker's share of the free memory and there are at least as many files as
# workers. Otherwise the point counts of the files are read from their spatial indexes (see
# plan_blocks), so each 500 m block gets the largest tile size, from 500 m down to 25 m, whose
# densest tile fits, and the data is tiled unless processing by file, with the files too large for
# the run's workers in later rounds with fewer (see worker_level), is estimated to take about as
# long (see BY_FILE_COST_RATIO). Without the indexes, or with size (m) given, one size is used
# for all the data (see plan_one_size). blocks (a data frame of bx, by and size) are the block
# sizes of an earlier run, as a resumed run needs, and done the "x y" corners of its tiles with
# complete outputs (see plan_blocks). bytes_per_point is the memory the tool's algorithm needs per
# point (see BYTES_PER_POINT). Returns list(workers, chunk_size, fits, budget, blocks, budgets,
# largest, need or tiles): largest is the points of the largest chunk the workers process (see
# largest_chunk); chunk_size is 0 to process by file, or else the largest tile size; blocks is
# NULL for one size; fits is FALSE when a file or tile may not fit even one worker; budgets are
# worker_budgets(); need is the workers each file fits, by file, and tiles each tile's (with
# blocks).
plan_tiling <- function(ctg, tiling, max_workers, free_mem, buffer, cell = 50, size = NULL, blocks = NULL,
                        bytes_per_point = BYTES_PER_POINT, done = NULL) {
    d <- ctg@data
    pts <- d$Number.of.point.records
    if (!is.null(size) || !is.null(blocks)) tiling <- "tiling"
    budget_for <- function(workers) points_per_worker(free_mem, workers, bytes_per_point)
    # Only worker counts that leave each worker memory for points, and enough points to be worth
    # starting
    max_workers <- max(1, min(max_workers, floor(sum(pts) / MIN_POINTS_PER_WORKER)))
    while (max_workers > 1 && budget_for(max_workers) <= 0) max_workers <- max_workers - 1
    budgets <- worker_budgets(free_mem, max_workers, bytes_per_point)
    done_plan <- function(p) {
        p$budgets <- budgets
        p
    }
    # By file, each file in the round of the workers it fits (see worker_level), the run's workers
    # those with the least estimated time (see rounds_cost), the most of them when several tie.
    # file_pts are the points each file's tile reads, its buffer included when known. A file too
    # large for even one worker (need 0, fits FALSE) is processed in the last round, alone, so it
    # doesn't hold the other files to one worker.
    by_file <- function(file_pts) {
        need <- workers_for(file_pts, budgets)
        best <- best_workers(file_pts, pmax(need, 1), max_workers)
        done_plan(list(workers = best$workers, chunk_size = 0, fits = all(need > 0), budget = budgets[best$workers],
                       blocks = NULL, need = need, pts = file_pts, cost = best$cost,
                       largest = largest_chunk(file_pts, need, best$workers)))
    }

    # Without the density grid, a file's buffer is taken to be as dense as the file
    w <- pmax(d$Max.X - d$Min.X, 1)
    h <- pmax(d$Max.Y - d$Min.Y, 1)
    buffered <- pts * (w + 2 * buffer) * (h + 2 * buffer) / (w * h)
    if (tiling == "auto" && max(buffered) <= budgets[max_workers] && nrow(d) >= max_workers) return(by_file(buffered))

    print(paste0("Reading the point density of ", nrow(d), " file(s) from their spatial index..."))
    g <- tryCatch(point_count_grid(d$filename, cell), error = function(e) {
        print(paste0("Warning! Could not read or build a spatial index (", conditionMessage(e),
                     "); sizing the tiles by each file's average density instead."))
        NULL
    })
    # The files with their buffers, from the density grid; a file's points can be outside the
    # grid's cells only by rounding. Taken as dense as the file, a 100 m tile's 20 m buffer
    # nearly doubled its points, so dense tiles that fit were planned as too large.
    file_pts <- if (is.null(g)) buffered else
        pmax(pts, grid_rect_points(g, d$Min.X - buffer, d$Min.Y - buffer, d$Max.X + buffer, d$Max.Y + buffer))
    if (tiling == "by_file") return(by_file(file_pts))
    # the files' extents, to leave out tiles that only touch the data's edge (see edge_only)
    if (!is.null(g)) attr(g, "extents") <- as.data.frame(d)[, c("Min.X", "Max.X", "Min.Y", "Max.Y")]
    if (is.null(g) || !is.null(size)) {
        p <- plan_one_size(d, g, max_workers, free_mem, buffer, size, cell, bytes_per_point)
        # Files that fit the workers the tiles would have are processed whole, keeping their names
        if (tiling == "auto" && max(buffered) <= budget_for(p$workers) && nrow(d) >= p$workers) return(by_file(buffered))
        return(done_plan(p))
    }
    p <- plan_blocks(g, max_workers, free_mem, buffer, blocks, bytes_per_point, done)
    if (tiling == "auto") {
        f <- by_file(file_pts)
        # by file whenever its files fit and the tiles don't, however much faster the tiles are
        # estimated to be: a tile too large runs out of memory. Otherwise by file when tiling isn't
        # much faster, unless only the tiles fit.
        if (f$fits && !p$fits) return(f)
        if ((f$fits || !p$fits) && f$cost <= BY_FILE_COST_RATIO * p$cost) return(f)
    }
    done_plan(p)
}

# Tile sizes for each 500 m block, and the workers (see plan_tiling), from point_count_grid()'s
# grid g. A block gets the largest of TILE_SIZES whose densest tile, with its buffer, fits in a
# worker's share of the free memory. More workers have less memory each, so smaller tiles that
# read more buffer; a tile too dense for even the smallest size goes to a later round with fewer
# workers (see worker_level). The workers are chosen for the least estimated time (see
# rounds_cost), buffers included. Tiles are no larger than the data's area shared out, so every
# worker has one. Returns tiles too: each tile's x, y, size and the workers it fits (need). With
# blocks of an earlier run, their sizes are kept. Tiles whose corner ("x y") is in done have
# complete outputs and are skipped, so they count neither in the fit nor in the workers' share.
plan_blocks <- function(g, max_workers, free_mem, buffer, blocks = NULL, bytes_per_point = BYTES_PER_POINT,
                        done = NULL) {
    key <- function(t) paste(t$bx, t$by)
    tiles <- lapply(TILE_SIZES, function(size) {
        t <- tile_points(g, size, buffer)
        t <- t[t$own > 0, ]
        # only the tiles of the size their block was cut at in the earlier run can be done
        if (!is.null(blocks) && length(done)) {
            cut <- blocks$size[match(key(t), paste(blocks$bx, blocks$by))]
            t <- t[!(paste(t$x, t$y) %in% done & !is.na(cut) & cut == size), ]
        }
        t
    })
    all_tiles <- do.call(rbind, tiles)
    data_blocks <- all_tiles[!duplicated(key(all_tiles)), c("bx", "by")]
    k <- key(data_blocks)
    # one row per block, one column per tile size; 0 for a block with no tile left of that size
    per_block <- function(f) {
        matrix(sapply(tiles, function(t) {
            v <- if (nrow(t)) tapply(t$pts, key(t), f)[k] else rep(NA, length(k))
            ifelse(is.na(v), 0, v)
        }), nrow = length(k))
    }
    densest <- per_block(max)
    area <- nrow(tiles[[length(TILE_SIZES)]]) * min(TILE_SIZES)^2
    fixed <- NULL
    if (!is.null(blocks)) fixed <- match(blocks$size[match(k, paste(blocks$bx, blocks$by))], TILE_SIZES)
    budgets <- worker_budgets(free_mem, max_workers, bytes_per_point)
    block_of <- lapply(tiles, function(t) match(key(t), k))

    plan_for <- function(workers) {
        budget <- budgets[workers]
        allowed <- TILE_SIZES <= max(sqrt(area / workers), min(TILE_SIZES))
        ok <- densest <= budget & matrix(allowed, nrow(densest), length(TILE_SIZES), byrow = TRUE)
        chosen <- apply(ok, 1, function(r) if (any(r)) which(r)[1] else length(TILE_SIZES))
        if (!is.null(fixed)) chosen <- ifelse(is.na(fixed), chosen, fixed)
        # the tiles of each block at its size; those too large for this many workers are processed
        # in later rounds with fewer (see worker_level)
        t <- do.call(rbind, lapply(seq_along(TILE_SIZES), function(s) {
            x <- tiles[[s]][chosen[block_of[[s]]] == s, c("x", "y", "pts")]
            if (nrow(x)) x$size <- TILE_SIZES[s] else x$size <- numeric(0)
            x
        }))
        # a tile too large for even one worker (need 0) is processed in the last round, alone
        need <- workers_for(t$pts, budgets)
        list(workers = workers, fits = all(need > 0), budget = budget, chosen = chosen, n = nrow(t),
             cost = if (nrow(t)) rounds_cost(t$pts, pmax(need, 1), workers) else Inf,
             tiles = data.frame(x = t$x, y = t$y, size = t$size, need = need, pts = t$pts))
    }
    plans <- lapply(seq_len(max_workers), plan_for)
    valid <- Filter(function(p) p$n >= p$workers, plans)
    p <- if (length(valid)) valid[[which.min(sapply(valid, `[[`, "cost"))]] else plans[[1]]
    if (p$n) {
        # no more workers than the tiles fit
        p$workers <- max(worker_level(pmax(p$tiles$need, 1), p$workers))
        p$budget <- budgets[p$workers]
    }
    sizes <- TILE_SIZES[p$chosen]
    list(workers = p$workers, chunk_size = max(sizes), fits = p$fits, budget = p$budget, cost = p$cost,
         tiles = p$tiles, blocks = data.frame(bx = data_blocks$bx, by = data_blocks$by, size = sizes),
         largest = largest_chunk(p$tiles$pts, p$tiles$need, p$workers))
}

# One tile size for all the data (see plan_tiling), when the files' spatial indexes can't be read
# (g NULL) or the size is given: the most workers, up to max_workers and the number of tiles,
# whose tiles fit in their share of the free memory. Tiles are sized for the densest data and give
# every worker one, and are at least 10 buffers wide so the buffer adds under ~45% to each read,
# down to 3 buffers wide on data too dense for that. Density is read from the grid g of point
# counts, or else is each file's average.
plan_one_size <- function(d, g, max_workers, free_mem, buffer, size = NULL, cell = 50,
                          bytes_per_point = BYTES_PER_POINT) {
    pts <- d$Number.of.point.records
    area <- (d$Max.X - d$Min.X) * (d$Max.Y - d$Min.Y)
    density <- max(pts / area)
    min_size <- 10 * buffer
    smallest <- 3 * buffer
    # Points in the densest chunk of `size` m, with its buffer
    densest <- function(size) {
        if (is.null(g)) density * (size + 2 * buffer)^2
        else window_max(g, ceiling((size + 2 * buffer) / cell))
    }
    # Tiles a run makes: the chunks (aligned at 0, 0) that the files' extents touch
    n_tiles <- function(size) {
        cells <- unlist(lapply(seq_len(nrow(d)), function(i) {
            xs <- seq(floor(d$Min.X[i] / size), floor(d$Max.X[i] / size))
            ys <- seq(floor(d$Min.Y[i] / size), floor(d$Max.Y[i] / size))
            outer(xs, ys, paste)
        }))
        length(unique(cells))
    }
    # The plan for `workers`, or NULL if their tiles don't fit (always a plan for 1 worker)
    plan_for <- function(workers) {
        budget <- points_per_worker(free_mem, workers, bytes_per_point)
        s <- size
        if (is.null(s)) {
            chunk_area <- min(max(budget, 0) / density, sum(area) / workers)
            s <- max(floor(sqrt(chunk_area) / cell) * cell, min_size)
            # Below min_size only when the densest chunk doesn't fit otherwise
            while (densest(s) > budget && (s > min_size || s - cell >= smallest)) s <- s - cell
        }
        fits <- densest(s) <= budget
        if (!fits && workers > 1) return(NULL)
        list(workers = workers, chunk_size = s, fits = fits, budget = budget, blocks = NULL,
             largest = densest(s))
    }

    # Fewer workers when their tiles don't fit, and no more workers than tiles, as each worker
    # costs a start-up and memory; fewer workers may then allow larger tiles, so plan again
    workers <- max_workers
    repeat {
        p <- plan_for(workers)
        if (is.null(p)) {
            workers <- workers - 1
            next
        }
        n <- n_tiles(p$chunk_size)
        if (n < p$workers) {
            workers <- max(1, n)
            next
        }
        return(p)
    }
}

# Where a tiled run keeps its tile size for each 500 m block, next to its outputs: out_template
# with "tiles" for {*}, e.g. "tiles_csfgnd_upto30cm_cloth150cm_hard.csv"
tile_plan_file <- function(out_template) paste0(sub("{*}", "tiles", out_template, fixed = TRUE), ".csv")

# The lidR (OpenMP) threads each of `workers` workers gets: an equal share of the max_workers
# processes allowed, at most the CPU cores. Memory often allows fewer workers than cores (dense
# files, or the TIN tools' memory per point), and with one thread each the other cores sat idle;
# lidR's multi-threaded steps (rasterizing, interpolating, normalizing, filtering) can use them.
# workers x threads stays within the cores, so lidR keeps them: it sets the workers to one thread
# when they would oversubscribe the cores.
worker_threads <- function(workers, max_workers) {
    cores <- min(max(1, max_workers), max(1, parallelly::availableCores()))
    max(1L, as.integer(floor(cores / max(1, workers))))
}

# Start `workers` R workers with future::plan(multisession), each with worker_threads() lidR
# threads, and return the threads per worker; the caller resets the plan. The workers start with
# OMP_NUM_THREADS set to their threads: R's BLAS (Intel MKL in the conda environment) commits
# ~0.2 GB per OpenMP thread when sf and terra load, so a worker left at the default of one thread
# per core committed ~4.6 GB on 20 cores before reading a point, and several times that on a large
# server, all counted by the tool's memory limit. OMP_NUM_THREADS also caps lidR's threads, so it is
# set to the threads the worker uses. New tools should start their workers with this.
#
# The workers are mirai daemons (future.mirai) when that package is installed, else R sessions
# (future's multisession). lidR hands the tiles to the workers one at a time and, after each,
# asks future whether each running tile is done. With multisession that check waits on the
# worker's socket, and on Windows R's socketSelect takes ~0.2 s however short its timeout, so
# handing out a tile took ~0.2 s per tile running: 46 workers on files of about a minute kept only
# ~12-16 of them busy, the others never getting a file. mirai's check doesn't wait, so tiles are
# handed out every ~0.3 s whatever the workers, and all of them are kept busy (16 of 16 against
# 11 of 16 in a test, in 75 s against 137 s).
start_workers <- function(workers, max_workers, threads = worker_threads(workers, max_workers)) {
    old <- Sys.getenv("OMP_NUM_THREADS", unset = NA)
    Sys.setenv(OMP_NUM_THREADS = threads)
    on.exit(if (is.na(old)) Sys.unsetenv("OMP_NUM_THREADS") else Sys.setenv(OMP_NUM_THREADS = old), add = TRUE)
    if (requireNamespace("future.mirai", quietly = TRUE)) {
        future::plan(future.mirai::mirai_multisession, workers = workers)
    } else {
        future::plan(future::multisession, workers = workers)
    }
    set_lidr_threads(threads)
    threads
}

# Set how a catalog is split for processing, start its R workers and set where its outputs go.
# tiling is one of:
#   "auto"    tile only when a file is too large for the free memory or there are fewer files
#             than workers, otherwise process by file
#   "by_file" process each file as one tile, keeping the file names; when a file is too large for
#             the free memory, warns and tiles the data as "tiling" does instead
#   "tiling"  always split into tiles sized for the free memory and the data's density
# The most workers, up to max_workers, whose tiles fit in the free memory are started with
# future::plan(multisession), sharing the cores as lidR threads as far as the memory their tiles
# leave allows (see worker_threads_for); the caller resets the plan. out_template
# is the output path with {*} for the input file name; when the data is tiled, {*} becomes the
# tile's lower-left corner. buffer (m) defaults to the catalog's. Tile sizes that vary with the
# density are kept in ctg@chunk_options$blocks and saved in tile_plan_file(); select_tiles then
# splits the run into one lidR run per size. With skip_existing, the 500 m blocks of an earlier
# run that have outputs keep their tile size, so a resumed run makes the same tiles there, and the
# blocks without outputs are planned again for the free memory now. tile_size (m) fixes one size
# for all the data. bytes_per_point is the memory the tool's algorithm needs per point, measured
# for each tool (see BYTES_PER_POINT and the figures after it); a new tool should measure its own.
# Whether the densest tile fits a
# worker is kept in ctg@chunk_options$fits; fit_warning = FALSE leaves warning about it to the
# caller. sizing_only = TRUE only sizes the tiles for a tool that processes them later, as Tile
# LiDAR Data does: no workers are started, as the caller starts its own to cut the tiles.
apply_tiling <- function(ctg, tiling, max_workers, free_mem, out_template, buffer = opt_chunk_buffer(ctg),
                         skip_existing = FALSE, tile_size = NULL, fit_warning = TRUE,
                         bytes_per_point = BYTES_PER_POINT, sizing_only = FALSE) {
    if (!tiling %in% c("auto", "by_file", "tiling")) stop("Unknown tiling option: ", tiling)
    ensure_lax(ctg@data$filename)
    # a tool's memory per point that depends on its data (see tin_bytes_per_point), read now that
    # the files have their .lax indexes
    if (is.function(bytes_per_point)) bytes_per_point <- bytes_per_point(ctg)
    opt_chunk_buffer(ctg) <- buffer
    ctg <- write_outputs_whole(ctg, dirname(out_template))
    plan_file <- tile_plan_file(out_template)
    size <- tile_size
    blocks <- NULL
    done <- NULL
    resume_by_file <- isTRUE(skip_existing) && is.null(tile_size) && tiling == "auto" && !file.exists(plan_file) &&
        by_file_outputs_exist(ctg, out_template)
    if (resume_by_file) {
        # Tiling now would name the outputs by tile corner and make them all again beside the
        # earlier run's. A tiled run leaves its plan_file, and its outputs are named by corner,
        # which only input files named by corner (as lidar_tile's) can match.
        print("Resuming an earlier run that processed the LiDAR data by file, as its outputs are named after the input files...")
        tiling <- "by_file"
    }
    if (isTRUE(skip_existing) && is.null(tile_size) && !resume_by_file) {
        if (file.exists(plan_file)) {
            blocks <- utils::read.csv(plan_file)
            # Output corners can be off the tile grid by under a cell where the raster's cells
            # don't divide the tile, so they are snapped to the 25 m that every tile size is a
            # multiple of
            corners <- round(output_corners(out_template, complete = TRUE) / 25) * 25
            done <- unique(paste(corners$x, corners$y))
            started <- paste(floor(corners$x / TILE_BLOCK) * TILE_BLOCK, floor(corners$y / TILE_BLOCK) * TILE_BLOCK)
            kept <- paste(blocks$bx, blocks$by) %in% started
            print(paste0("Resuming an earlier run with its tile sizes, from ", basename(plan_file), ", for the ",
                         sum(kept), " block(s) with outputs; the other ", sum(!kept),
                         " block(s) are tiled again for the free memory now..."))
            blocks <- blocks[kept, , drop = FALSE]
        } else {
            size <- existing_tile_size(out_template)
            if (!is.null(size)) {
                print(paste0("Resuming an earlier run with ", size, " m tiles, the size of its outputs..."))
            }
        }
    }
    p <- plan_tiling(ctg, tiling, max(1, max_workers), free_mem, buffer, size = size, blocks = blocks,
                     bytes_per_point = bytes_per_point, done = done)
    if (tiling == "by_file" && !p$fits && is.null(size) && is.null(blocks)) {
        # A file too large for a worker could stop the tool at its memory limit, so the data is
        # tiled when that makes every tile fit (a single large file); when it doesn't (files
        # already cut to tiles, in data too dense for even the smallest), the files are kept,
        # with those too large processed last, alone
        tiled <- plan_tiling(ctg, "tiling", max(1, max_workers), free_mem, buffer, bytes_per_point = bytes_per_point)
        if (tiled$fits) {
            print(paste0(too_large_files(ctg, p, bytes_per_point), "so the data is tiled instead of processed by file."))
            p <- tiled
        }
    }
    if (sizing_only) {
        # Tile LiDAR Data printed "Using 1 of up to 2 worker(s)" here and then "Cutting ... with 2
        # worker(s)": the tiles are sized for the workers of a tool that processes them later
        threads <- 1L
        print(paste0("Sizing the tiles for a tool that processes them with ", p$workers, " of up to ",
                     max_workers, " worker(s): ", round(free_mem / 1e9, 1), " GB free memory allows about ",
                     round(max(p$budget, 0) / 1e6, 1), " million points per worker."))
    } else {
        threads <- start_workers(p$workers, max_workers,
                                 threads = worker_threads_for(p$workers, max_workers, free_mem, p$largest, bytes_per_point))
        print(paste0("Using ", p$workers, " of up to ", max_workers, " worker(s), with ", threads,
                     " thread(s) each: ", round(free_mem / 1e9, 1), " GB free memory allows about ",
                     round(max(p$budget, 0) / 1e6, 1), " million points per worker."))
    }
    # The run's workers, for select_tiles to split it into rounds and catalog_run to start them
    ctg@chunk_options$workers <- p$workers
    ctg@chunk_options$max_workers <- max_workers
    ctg@chunk_options$budgets <- p$budgets
    # for the threads of later rounds' workers (see catalog_run)
    ctg@chunk_options$threads <- threads
    ctg@chunk_options$free_mem <- free_mem
    ctg@chunk_options$bytes_per_point <- bytes_per_point
    # A plan left by an earlier run would mislead a later resume
    if (is.null(p$blocks) && is.null(blocks) && file.exists(plan_file)) file.remove(plan_file)
    if (p$chunk_size == 0) {
        print(paste0("Processing the LiDAR data by file with ", p$workers, " worker(s)..."))
        # lidR makes no tile for a file whose points are all on a line or at one place (an extent
        # of no area) but still names the tiles after the files in order, so every later file's
        # output took the name of the file before it. Such a file can't give a raster anyway.
        d <- ctg@data
        flat <- d$Max.X <= d$Min.X | d$Max.Y <= d$Min.Y
        if (!p$fits && fit_warning) {
            print(paste0(too_large_files(ctg, p, bytes_per_point), "and tiling the data wouldn't make them fit, so ",
                         "they are processed last, one at a time; close other programs if R runs out of memory."))
        }
        ctg@chunk_options$need <- data.frame(need = p$need, pts = p$pts)
        if (any(flat)) {
            print(paste0("Note: ", sum(flat), " file(s) are left out as their points cover no area (on a line or ",
                         "at one place): ", paste(basename(d$filename[flat]), collapse = ", "), "."))
            ctg <- ctg[!flat, ]
            ctg@chunk_options$need <- data.frame(need = p$need[!flat], pts = p$pts[!flat])
        }
        opt_output_files(ctg) <- out_template
        return(ctg)
    }
    if (!is.null(p$tiles)) ctg@chunk_options$tile_need <- p$tiles
    for_workers <- if (sizing_only) "" else paste0(" for ", p$workers, " worker(s)")
    if (is.null(p$blocks)) {
        print(paste0("Tiling the LiDAR data into ", p$chunk_size, " m chunks", for_workers, "..."))
    } else {
        utils::write.csv(p$blocks, plan_file, row.names = FALSE)
        n <- table(factor(p$blocks$size, levels = TILE_SIZES))
        n <- n[n > 0]
        print(paste0("Tiling the LiDAR data by its density", for_workers, ", in 500 m blocks of ",
                     paste0(names(n), " m tiles (", n, " block(s))", collapse = ", "), "..."))
        ctg@chunk_options$blocks <- p$blocks
    }
    ctg@chunk_options$fits <- p$fits
    if (!p$fits && fit_warning) {
        print(paste0("Warning! The densest tiles may not fit in the free memory; ",
                     "close other programs if R runs out of memory."))
    }
    # lidR warns about chunks under 250 m; the size here is chosen for the free memory, so it's quiet
    suppressMessages(opt_chunk_size(ctg) <- p$chunk_size)
    opt_chunk_alignment(ctg) <- c(0, 0)
    # A chunk can span several files, so outputs are named by their lower-left corner
    opt_output_files(ctg) <- sub("{*}", "{XLEFT}_{YBOTTOM}", out_template, fixed = TRUE)
    ctg
}

# The start of the warning about the files of a by-file plan p (see plan_tiling) too large for
# one worker
too_large_files <- function(ctg, p, bytes_per_point) {
    paste0("Warning! ", sum(p$need == 0), " file(s) are too large to process whole in the free memory (the largest, ",
           basename(ctg@data$filename[which.max(p$pts)]), ", needs about ",
           round((max(p$pts) * bytes_per_point + WORKER_FIXED_BYTES) / 1e9, 1), " GB with its buffer), ")
}

# The corners (x, y) of the outputs of an earlier run named by tile corner (see apply_tiling), as
# a data frame with one row per output file. Also finds outputs with a prefix before the corner,
# such as the hummock/hollow tool's CHH_ and HH_. With complete, only the files that were written
# completely (see output_complete).
output_corners <- function(out_template, complete = FALSE) {
    parts <- strsplit(basename(out_template), "{*}", fixed = TRUE)[[1]]
    prefix <- parts[1]
    suffix <- if (length(parts) > 1) parts[2] else ""
    files <- list.files(dirname(out_template), full.names = TRUE)
    names <- sub("^(CHH|HH)_", "", tools::file_path_sans_ext(basename(files)))
    keep <- startsWith(names, prefix) & endsWith(names, suffix)
    files <- files[keep]
    names <- names[keep]
    corner <- substr(names, nchar(prefix) + 1, nchar(names) - nchar(suffix))
    corners <- regmatches(corner, regexec("^(-?[0-9.]+)_(-?[0-9.]+)$", corner))
    ok <- lengths(corners) == 3
    if (complete && any(ok)) ok[ok] <- vapply(files[ok], output_complete, logical(1))
    data.frame(x = as.numeric(vapply(corners[ok], `[`, "", 2)),
               y = as.numeric(vapply(corners[ok], `[`, "", 3)))
}

# Whether an earlier run processed the catalog by file: an output named after an input file (see
# apply_tiling), with or without the hummock/hollow tool's CHH_ and HH_ prefixes
by_file_outputs_exist <- function(ctg, out_template) {
    expected <- vapply(tools::file_path_sans_ext(basename(ctg@data$filename)), function(name)
        sub("{*}", name, basename(out_template), fixed = TRUE), character(1))
    files <- list.files(dirname(out_template))
    names <- sub("^(CHH|HH)_", "", tools::file_path_sans_ext(files))
    any(expected %in% names)
}

# The size (m) of the tiles of an earlier run whose outputs are named by tile corner (see
# apply_tiling), from the corners of its outputs, or NULL when no two outputs show it.
existing_tile_size <- function(out_template) {
    corners <- output_corners(out_template)
    if (nrow(corners) < 2) return(NULL)
    steps <- unlist(lapply(corners, function(v) diff(sort(unique(v)))))
    steps <- steps[steps > 0]
    if (length(steps) == 0) NULL else min(steps)
}

# A write function for a lidR output driver that calls `write` with the output path, its argument
# named `path`, changed to <name>.partial.<ext>, and renames the file to its name once written. A
# tool stopped while writing a GeoTIFF left a file that opens and reads without error, its
# unwritten rows NA, so a resumed run (skip_existing) took it for complete (see output_complete)
# and the merged raster had a hole there; now a file has its name only when complete. The
# function travels to the R workers in the catalog, so it uses only base R and its arguments.
write_whole <- function(write, path) {
    force(write)
    force(path)
    function(...) {
        args <- list(...)
        final <- as.character(args[[path]])
        part <- sub("(\\.[A-Za-z0-9]+)$", ".partial\\1", final)
        if (identical(part, final)) part <- paste0(final, ".partial")
        args[[path]] <- part
        do.call(write, args)
        if (file.exists(final)) unlink(final)
        if (!file.rename(part, final)) stop("Could not rename ", part, " to ", basename(final), call. = FALSE)
        invisible(final)
    }
}

# The catalog with its LAS and raster output drivers writing each file whole (see write_whole),
# and the partial files a stopped run left in out_dir removed. Drivers of other outputs, such as
# the hummock/hollow tool's two rasters per tile, write their files whole themselves.
write_outputs_whole <- function(ctg, out_dir) {
    drivers <- ctg@output_options$drivers
    for (name in intersect(names(drivers), c("LAS", "SpatRaster", "Raster", "stars"))) {
        drivers[[name]]$write <- write_whole(drivers[[name]]$write, drivers[[name]]$path)
    }
    ctg@output_options$drivers <- drivers
    left <- list.files(out_dir, pattern = "\\.partial\\.(tif|las|laz)$", full.names = TRUE, ignore.case = TRUE)
    if (length(left)) {
        print(paste0("Removing ", length(left), " partly written file(s) of a run that stopped..."))
        file.remove(left)
    }
    ctg
}

# Whether an output file was written completely, as a run that stopped can leave the files it was
# writing cut short: a LAS file must hold all the points its header counts and a GeoTIFF's last row
# must be readable. Other files only need to exist.
output_complete <- function(f) {
    if (!file.exists(f)) return(FALSE)
    ext <- tolower(tools::file_ext(f))
    tryCatch({
        if (ext == "las") {
            h <- rlas::read.lasheader(f)
            n <- max(h[["Number of point records"]], h[["Extended number of point records"]])
            file.size(f) >= h[["Offset to point data"]] + h[["Point Data Record Length"]] * n
        } else if (ext == "tif") {
            r <- terra::rast(f)
            length(terra::values(r, row = terra::nrow(r), nrows = 1)) > 0
        } else if (ext == "laz") {
            rlas::read.lasheader(f)
            TRUE
        } else TRUE
    }, error = function(e) FALSE)
}

# Split a run into one lidR run (a round) per tile size, as apply_tiling's tiles can vary in size
# with the density, and per worker count, as files or tiles too large for the run's workers are
# processed after the others with fewer (see worker_level and chunk_need; a resumed run plans the workers for the tiles left), each round leaving
# out the tiles of the others; the round's workers are in its `workers`. Call it after apply_tiling and run
# the catalog with catalog_run. With skip_existing, also leave out the tiles whose outputs are all
# complete, so a rerun of a run that stopped resumes where it stopped. outputs(save) gives the
# files a tile writes from its output path without extension. The raster tools pass their cell
# size as res, since lidR then aligns the chunks to the raster. The skipped outputs are kept in
# ctg@chunk_options$kept_outputs, so they are merged with the new ones.
select_tiles <- function(ctg, skip_existing, outputs, res = NULL) {
    blocks <- ctg@chunk_options$blocks
    sizes <- if (is.null(blocks)) opt_chunk_size(ctg) else sort(unique(blocks$size), decreasing = TRUE)
    realignment <- if (is.null(res)) FALSE else list(res = res, start = c(0, 0))
    runs <- list()
    kept <- character(0)
    n_done <- n_all <- 0
    sized_info <- list()
    if (isTRUE(skip_existing)) {
        print("Checking which outputs of an earlier run are complete...")
        flush.console()
    }
    for (size in sizes) {
        sized <- ctg
        if (size > 0) suppressMessages(opt_chunk_size(sized) <- size)
        chunks <- suppressMessages(engine_chunks(sized, realignment, plot = FALSE))
        # By file, lidR names the tiles after the files in order, so a file it made no tile for
        # would give every later file's output the wrong name (see apply_tiling)
        if (size == 0 && length(chunks) != nrow(sized@data)) {
            stop("lidR made ", length(chunks), " tile(s) for ", nrow(sized@data), " file(s), so the outputs would ",
                 "be named after the wrong files; use tiling 'tiling' for this data.", call. = FALSE)
        }
        # the tiles of this size: those whose centre is in a block of this size
        mine <- rep(TRUE, length(chunks))
        if (!is.null(blocks)) {
            own <- paste(blocks$bx, blocks$by)[blocks$size == size]
            mine <- vapply(chunks, function(chunk) {
                paste(floor(chunk@center$x / TILE_BLOCK) * TILE_BLOCK,
                      floor(chunk@center$y / TILE_BLOCK) * TILE_BLOCK) %in% own
            }, logical(1))
        }
        # and not those that only touch the data's edge (see edge_only); by file, a tile is a file
        if (size > 0 && length(chunks) > 0) {
            bb <- t(vapply(chunks, function(chunk) as.numeric(chunk@bbox), numeric(4)))
            mine <- mine & !edge_only(bb[, 1], bb[, 2], bb[, 3], bb[, 4],
                                      as.data.frame(sized@data)[, c("Min.X", "Max.X", "Min.Y", "Max.Y")])
        }
        done <- rep(FALSE, length(chunks))
        if (isTRUE(skip_existing)) {
            done[mine] <- vapply(chunks[mine], function(chunk) {
                all(vapply(outputs(chunk@save), output_complete, logical(1)))
            }, logical(1))
        }
        kept <- c(kept, unlist(lapply(chunks[done], function(chunk) outputs(chunk@save))))
        n_done <- n_done + sum(done)
        n_all <- n_all + sum(mine)
        sized_info[[length(sized_info) + 1]] <- list(size = size, n = length(chunks), left = mine & !done,
                                                     fit = chunk_need(ctg, chunks, size))
    }
    if (isTRUE(skip_existing)) {
        if (n_done == 0) print("No tile has complete outputs yet, so all tiles are processed.")
        else print(paste0("Skipping ", n_done, " of ", n_all, " tile(s) whose outputs are complete; ",
                          n_all - n_done, " tile(s) left to process..."))
    }
    # The run's workers, and the round of each tile: the run's workers, or fewer for a tile too
    # large for them. A resumed run plans them for the tiles left: planned for all of them, a
    # run whose earlier run had done the small files first sized its workers for files it
    # skipped, and made rounds of one file.
    workers <- ctg@chunk_options$workers
    by_file <- length(sizes) == 1 && sizes == 0
    left_fit <- do.call(rbind, lapply(sized_info, function(s) if (!is.null(s$fit)) s$fit[s$left, , drop = FALSE]))
    if (!is.null(workers) && !is.null(left_fit) && nrow(left_fit) > 0) {
        if (n_done > 0) {
            workers <- best_workers(left_fit$pts, left_fit$need, length(ctg@chunk_options$budgets))$workers
            print(paste0("Using up to ", workers, " worker(s) for the ", nrow(left_fit), if (by_file) " file(s)" else " tile(s)",
                         " left."))
        }
        later <- sum(worker_level(left_fit$need, workers) < workers)
        if (later > 0) {
            print(paste0(later, " of the ", nrow(left_fit), if (by_file) " file(s)" else " tile(s)",
                         " are too large for ", workers, " worker(s), so they are processed after the others with fewer."))
        }
    }
    for (s in sized_info) {
        if (!any(s$left)) {
            runs[[length(runs) + 1]] <- list(size = s$size, drop = seq_len(s$n), n = 0)
            next
        }
        level <- if (is.null(workers)) rep(0, s$n)
                 else if (is.null(s$fit)) rep(workers, s$n)
                 else worker_level(s$fit$need, workers)
        # each level's workers; levels that start the same workers (a level with fewer tiles than
        # workers starts one per tile) are one round, as a tile fits fewer workers than its level
        levels <- sort(unique(level[s$left]), decreasing = TRUE)
        starts <- vapply(levels, function(l) {
            if (l > 0) round_workers(l, sum(s$left & level == l), ctg@chunk_options$budgets) else 0
        }, numeric(1))
        for (w in unique(starts)) {
            round <- s$left & level %in% levels[starts == w]
            runs[[length(runs) + 1]] <- list(size = s$size, drop = which(!round), n = sum(round),
                                             workers = if (w > 0) w,
                                             pts = if (is.null(s$fit)) Inf else max(s$fit$pts[round]))
        }
    }
    ctg@chunk_options$runs <- runs
    ctg@chunk_options$kept_outputs <- kept
    ctg
}

# The workers each of a run's chunks of `size` m (0 by file) fits and the points it reads, from
# apply_tiling's plan, as a data frame of need (see workers_for) and pts, one row per chunk; NULL
# when the plan has none (one tile size for all the data, or no workers set)
chunk_need <- function(ctg, chunks, size) {
    if (is.null(ctg@chunk_options$workers)) return(NULL)
    if (size == 0) {
        # by file, lidR makes the tiles in the order of the files (see select_tiles)
        f <- ctg@chunk_options$need
        if (is.null(f) || nrow(f) != length(chunks)) return(NULL)
        return(data.frame(need = pmax(f$need, 1), pts = f$pts))
    }
    t <- ctg@chunk_options$tile_need
    if (is.null(t)) return(NULL)
    corner <- function(v) floor(v / size) * size
    key <- vapply(chunks, function(chunk) paste(size, corner(chunk@center$x), corner(chunk@center$y)), "")
    i <- match(key, paste(t$size, t$x, t$y))
    # a tile the plan didn't count (rounding at the data's edge) fits the most workers, and is small
    data.frame(need = ifelse(is.na(i), length(ctg@chunk_options$budgets), pmax(t$need[i], 1)),
               pts = ifelse(is.na(i), 0, t$pts[i]))
}

# Run FUN(ctg), a lidR catalog function such as function(ctg) classify_ground(ctg, csf()), once for
# each round select_tiles made (a tile size, and the files or tiles too large for the run's workers
# with fewer), starting each round's workers, and stop with the error of a tile that fails. Each
# round reads the whole catalog, so its tiles' buffers hold the points of every file. Before each
# run, prints "R_TILES:<tiles done before it>:<tiles in all runs>", so the GUI counts the tiles of
# all runs. Returns the last run's results, unmerged (a list), or NULL when no tile is left to process.
catalog_run <- function(ctg, FUN) {
    tile_run$warned <- character(0)
    runs <- ctg@chunk_options$runs
    opt_merge(ctg) <- FALSE
    if (is.null(runs)) return(stop_on_tile_error(FUN(ctg)))
    total <- sum(sapply(runs, `[[`, "n"))
    if (total == 0) {
        print("All tiles have complete outputs; none is left to process.")
        return(NULL)
    }
    done <- 0
    result <- NULL
    started <- ctg@chunk_options$workers
    threads <- ctg@chunk_options$threads
    rounds <- sum(vapply(runs, function(run) run$n > 0, logical(1)))
    for (run in runs) {
        if (run$n == 0) next
        sized <- ctg
        if (run$size > 0) suppressMessages(opt_chunk_size(sized) <- run$size)
        sized@chunk_options$drop <- run$drop
        # lidR merges a run's results into one object (a catalog of the written files, say),
        # and fails with "subscript out of bounds" when every tile of the run was left out
        # (returned NULL), as a round holding only a file with nothing to normalize was. The
        # tools read their outputs from the files instead, so the results aren't merged.
        opt_merge(sized) <- FALSE
        workers <- ""
        if (!is.null(run$workers)) {
            if (!identical(as.numeric(run$workers), as.numeric(started))) {
                # threads from the memory this round's largest tile leaves (see worker_threads_for)
                o <- ctg@chunk_options
                threads <- if (is.null(o$free_mem)) 1 else
                    worker_threads_for(run$workers, o$max_workers, o$free_mem, run$pts, o$bytes_per_point)
                start_workers(run$workers, o$max_workers, threads = threads)
                started <- run$workers
            }
            workers <- paste0(" with ", run$workers, " worker(s), ", threads, " thread(s) each")
        }
        if (rounds > 1) {
            print(paste0("Processing ", run$n, if (run$size > 0) paste0(" tile(s) of ", run$size, " m") else " file(s)",
                         workers, "..."))
        }
        cat(sprintf("R_TILES:%d:%d\n", done, total))
        flush.console()
        result <- stop_on_tile_error(FUN(sized), done, total)
        done <- done + run$n
    }
    result
}

# Whether points x, y span an area, as a DTM needs: lidR masks the DTM with the convex hull of the
# ground points and triangulates them, and with all of them at one or two places, or on a line, the
# hull isn't a polygon (GEOS's "IllegalArgumentException: Invalid number of points in LinearRing",
# which sf can report as "scan() expected 'a real'") or there are fewer than 3 points to
# triangulate, which stopped the whole run.
spans_area <- function(x, y) {
    i <- grDevices::chull(x, y)
    if (length(i) < 3) return(FALSE)
    xs <- x[i]
    ys <- y[i]
    abs(sum(xs * c(ys[-1], ys[1]) - c(xs[-1], xs[1]) * ys)) > 0
}

# The input files a tile was read from, for messages ("a tile" for a LAS that isn't one)
chunk_files <- function(chunk) {
    if (methods::.hasSlot(chunk, "files")) paste(basename(chunk@files), collapse = ", ") else "a tile"
}

# The DTM of each tile of a catalog, as lidR's rasterize_terrain(ctg, res, algorithm) makes it, but
# a tile whose ground points don't span an area (see spans_area), such as a sliver at the edge of
# the data, is left out with a warning naming its files instead of stopping the run; the tiles
# around it cover its area.
rasterize_terrain_tiles <- function(ctg, res, algorithm) {
    opt_select(ctg) <- "xyzc"
    opt_filter(ctg) <- paste("-keep_class 2 9", opt_filter(ctg))
    dtm_tile <- function(chunk, res, algorithm) {
        las <- readLAS(chunk)
        if (is.empty(las)) return(NULL)
        if (!spans_area(las$X, las$Y)) {
            warning("Left out ", chunk_files(chunk), ": its ", npoints(las),
                    " ground point(s) don't span an area, so no DTM can be made there.", call. = FALSE)
            return(NULL)
        }
        dtm <- rasterize_terrain(las, res = res, algorithm = algorithm)
        terra::crop(dtm, terra::ext(as.numeric(sf::st_bbox(chunk))[c(1, 3, 2, 4)]))
    }
    options <- list(need_buffer = TRUE, drop_null = TRUE, automerge = TRUE,
                    raster_alignment = list(res = res, start = c(0, 0)))
    catalog_apply(ctg, dtm_tile, res = res, algorithm = algorithm, .options = options)
}

# Each tile of a catalog normalized, as lidR's normalize_height(ctg, algorithm) makes it (the tile
# read with its buffer, normalized, the buffer cropped off and the tile written), but a tile whose
# ground points (class 2 and 9) don't span an area (see spans_area) is left out with a warning
# naming its files: a file of a few points, all at Z = 0 and none of them ground, stopped the whole
# run with "Internal error in C_interpolate_delaunay: cannot triangulate less than 3 points". So
# is a tile the algorithm can't interpolate for another such reason.
normalize_tiles <- function(ctg, algorithm) {
    opt_select(ctg) <- "*"
    normalize_tile <- function(chunk, algorithm) {
        las <- readLAS(chunk)
        if (is.empty(las)) return(NULL)
        ground <- las$Classification %in% c(2L, 9L)
        # named by its output file, as report_left_out_tiles lists it; the count is of the tile's
        # own points, the ones missing from the output, not of its buffer's
        left_out <- function(why) {
            tile <- if (length(chunk@save) && nzchar(chunk@save)) basename(chunk@save) else chunk_files(chunk)
            own <- sum(las$buffer == lidR:::LIDRNOBUFFER)
            warning("Left out tile ", tile, " (read from ", chunk_files(chunk), "): its ", own,
                    " point(s) can't be normalized from the ", sum(ground), " ground point(s) within its ",
                    chunk@buffer, " m buffer (", why, ").", call. = FALSE)
            NULL
        }
        if (sum(ground) < 3 || !spans_area(las$X[ground], las$Y[ground])) return(left_out("they don't span an area"))
        # add_lasattribute keeps the elevations in a Zref attribute, written to the file, which
        # marks it as normalized (see las_file_normalization)
        las <- tryCatch(normalize_height(las, algorithm, add_lasattribute = TRUE), error = function(e) {
            msg <- conditionMessage(e)
            if (!grepl("triangulate|No ground points|Interpolation failed|NAs everywhere", msg)) stop(e)
            left_out(trimws(msg))
        })
        if (is.null(las)) return(NULL)
        # the buffer cropped off, as lidR does for a tile it reads itself (engine_crop)
        buffer <- NULL
        las <- filter_poi(las, buffer == lidR:::LIDRNOBUFFER)
        if (is.empty(las)) NULL else las
    }
    options <- list(need_buffer = TRUE, drop_null = TRUE, need_output_file = TRUE, automerge = TRUE)
    catalog_apply(ctg, normalize_tile, algorithm = algorithm, .options = options)
}

# An empty raster of resolution res, on the grid that starts at 0, 0, covering the points of las with
# one cell to spare on each side. Given a resolution, lidR rounds the bounding box of the points to
# the grid in floating point, and when the lowest or leftmost point lies on a cell edge, the
# rounded edge can come out a hair (1e-9 m) inside it: pitfree then stops the whole run with "C++
# unexpected internal error in 'filter_with_grid': point out of raster". The spare cell keeps every
# point inside; the tile's raster is cropped to the tile afterwards.
canopy_template <- function(las, res) {
    bb <- as.numeric(sf::st_bbox(las))
    ext <- terra::ext(floor(bb[1] / res) * res - res, ceiling(bb[3] / res) * res + res,
                      floor(bb[2] / res) * res - res, ceiling(bb[4] / res) * res + res)
    crs <- sf::st_crs(las)
    terra::rast(ext, resolution = res, crs = if (is.na(crs)) "" else crs$wkt)
}

# The DSM or CHM of each tile of a catalog, as lidR's rasterize_canopy(ctg, res, algorithm, ...)
# makes it, but a tile whose points don't span an area (see spans_area) is left out with a warning
# naming its files: with dsmtin, it stopped the whole run ("Interpolation failed in the first
# layer (NAs everywhere)"). So is a tile the algorithm finds nothing to interpolate in: pit-free
# triangulates only the first returns above each of its height thresholds, the lowest 0, so a
# tile whose first returns are at or below Z = 0 (a file with broken or zero elevations, say)
# stopped the run with "Interpolation failed (NAs everywhere)".
rasterize_canopy_tiles <- function(ctg, res, algorithm, ...) {
    opt_select(ctg) <- "xyzr"
    if (opt_wall_to_wall(ctg)) opt_chunk_buffer(ctg) <- 2
    canopy_tile <- function(chunk, res, algorithm, ...) {
        las <- readLAS(chunk)
        if (is.empty(las)) return(NULL)
        if (!spans_area(las$X, las$Y)) {
            warning("Left out ", chunk_files(chunk), ": its ", npoints(las),
                    " point(s) don't span an area, so no DSM or CHM can be made there.", call. = FALSE)
            return(NULL)
        }
        chm <- tryCatch(rasterize_canopy(las, canopy_template(las, res), algorithm, ...), error = function(e) {
            msg <- conditionMessage(e)
            if (!grepl("Interpolation failed|not enought points to triangulate|No first returns found", msg)) stop(e)
            first <- las$Z[las$ReturnNumber == 1L]
            warning("Left out ", chunk_files(chunk), ": no DSM or CHM could be interpolated from its ",
                    length(first), " first return(s)",
                    if (length(first)) paste0(" (Z from ", round(min(first), 2), " to ", round(max(first), 2), ")"),
                    ": ", msg, call. = FALSE)
            NULL
        })
        if (is.null(chm)) return(NULL)
        terra::crop(chm, terra::ext(as.numeric(sf::st_bbox(chunk))[c(1, 3, 2, 4)]))
    }
    options <- list(need_buffer = TRUE, drop_null = TRUE, automerge = TRUE,
                    raster_alignment = list(res = res, start = c(0, 0)))
    catalog_apply(ctg, canopy_tile, res = res, algorithm = algorithm, ..., .options = options)
}

# Stop the R workers, as the tools do on exit. When the tool is stopping on an error, a worker that
# died (out of memory, say) makes future's clean-up fail on its connection; future catches that,
# but the caught "invalid connection" still replaces the message geterrmessage() gives, which is
# what rpy2 reports to Python, so the tile's error was lost. The message is kept as it was, the way
# base R's try() sets it.
reset_plan <- function() {
    msg <- geterrmessage()
    tryCatch(future::plan(future::sequential), error = function(e) NULL)
    if (!identical(geterrmessage(), msg)) .Internal(seterrmessage(msg))
    invisible(NULL)
}

# The lines that report the tiles' warnings, one warning per tile in warned: each message once, with
# the number of tiles that gave it. Messages that differ only in their numbers are one line, with
# the range of each number that differs: "Interpolation of 1198 points failed ..." came once per
# tile with its own count, so a run of 2392 tiles printed a line for each, and now prints
# "Warning from 9 tile(s): Interpolation of 416 to 347838 points failed ...". Only
# whole numbers standing as words count, not those in file names such as n_526600_6235400.las.
warning_lines <- function(warned) {
    num <- "(?<![[:alnum:]_.])[0-9]+(?![[:alnum:]_]|\\.[0-9])"
    template <- gsub(num, "#", warned, perl = TRUE)
    vapply(sort(unique(template)), function(t) {
        w <- unique(warned[template == t])
        line <- w[1]
        if (length(w) > 1) {
            nums <- do.call(rbind, lapply(regmatches(w, gregexpr(num, w, perl = TRUE)), as.numeric))
            lo <- apply(nums, 2, min)
            hi <- apply(nums, 2, max)
            regmatches(line, gregexpr(num, line, perl = TRUE)) <-
                list(ifelse(lo == hi, sprintf("%.0f", lo), sprintf("%.0f to %.0f", lo, hi)))
        }
        paste0("Warning from ", sum(template == t), " tile(s): ", line)
    }, character(1), USE.NAMES = FALSE)
}

# The tiles' warnings of the last catalog_run, over all its rounds, for a tool to sum up after it
tile_run <- new.env()
tile_run$warned <- character(0)

# After Normalize, sum up the tiles normalize_tiles left out: their warnings come at the end of each
# round, and one round's can scroll away among the next rounds' progress, after which the run ended
# with only "Normalize lidar data...Done". A tile with no ground within its buffer, under a building,
# dense canopy or water wider than the buffer, is the usual case, and a larger buffer fixes it.
report_left_out_tiles <- function(buffer) {
    left <- unique(grep("^Left out tile ", tile_run$warned, value = TRUE))
    if (!length(left)) return(invisible(NULL))
    tiles <- sub("^Left out tile (.+?) \\(read from .*", "\\1", left)
    pts <- suppressWarnings(as.numeric(sub(".*\\): its ([0-9]+) point\\(s\\) can't.*", "\\1", left)))
    print(paste0("Warning! ", length(left), " tile(s) were left out, so ", format(sum(pts, na.rm = TRUE), big.mark = ","),
                 " point(s) are missing from the output: ", paste(tiles, collapse = ", "),
                 ". A tile with too few ground points within the ", buffer, " m buffer needs a larger buffer, ",
                 "which also needs more memory."))
    invisible(NULL)
}

# Evaluate a lidR catalog call such as classify_ground(ctg, ...) and stop with the error of a tile
# that failed. lidR stops at the first tile that fails (opt_stop_early), but unless it is the first
# tile it only reports the error as a message and returns the tiles done so far, so a run that
# stopped would look finished, or fail later on an empty result with an unrelated error. done and
# total count the tiles of all runs (see catalog_run), to name the tile among them. A tile that
# finishes with a warning shows as state ⚠, and lidR keeps its warning to itself, so the warnings
# are printed once each after the run, with the number of tiles that gave them. A worker that
# dies, as when the memory limit stops it in the middle of an allocation, reports no error of its
# own: the main R session only finds its connection gone ("invalid connection" or a FutureError),
# so that is explained instead.
stop_on_tile_error <- function(expr, done = 0, total = NULL) {
    tile <- NULL
    error <- character(0)
    warned <- character(0)
    on.exit({
        tile_run$warned <- c(tile_run$warned, warned)
        for (line in warning_lines(warned)) print(line)
    })
    worker_lost <- function(e) {
        inherits(e, "FutureError") ||
            grepl("invalid connection|error (reading from|writing to) connection|ignoring SIGPIPE",
                  conditionMessage(e))
    }
    result <- withCallingHandlers(
        tryCatch(expr, error = function(e) {
            if (worker_lost(e)) {
                stop("An R worker stopped while processing a tile (", trimws(conditionMessage(e)),
                     "), most likely because it ran out of memory, so the run stopped.",
                     "\nRun the tool again with skip_existing set to true to resume; close other programs ",
                     "or use fewer processes if it stops again.", call. = FALSE)
            }
            if (is.null(tile)) stop(e) else NULL
        }),
        warning = function(w) {
            warned <<- c(warned, trimws(conditionMessage(w)))
            invokeRestart("muffleWarning")
        },
        message = function(m) {
            text <- trimws(conditionMessage(m))
            failed <- regmatches(text, regexec("An error occurred when processing the chunk (\\d+)", text))[[1]]
            if (length(failed)) tile <<- done + as.numeric(failed[2])
            else if (!is.null(tile)) error <<- c(error, text)
        })
    if (!is.null(tile)) {
        stop("Tile ", tile, if (!is.null(total)) paste0(" of ", total), " failed, so the run stopped: ",
             paste(error, collapse = " "),
             "\nRun the tool again with skip_existing set to true to resume from this tile.", call. = FALSE)
    }
    result
}

# File name suffix of the ground classification outputs, from its parameters: the ground threshold
# and the cloth resolution to the nearest cm (no decimal point, which would read like an extension),
# and the cloth's rigidness, e.g. "_csfgnd_upto30cm_cloth150cm_hard"
csf_output_suffix <- function(class_threshold, cloth_resolution, rigidness) {
    cm <- function(m) format(round(m * 100), scientific = FALSE, trim = TRUE)
    stiffness <- c("soft", "standard", "hard")[as.integer(rigidness)]
    if (is.na(stiffness)) stiffness <- paste0("rig", rigidness)
    paste0("_csfgnd_upto", cm(class_threshold), "cm_cloth", cm(cloth_resolution), "cm_", stiffness)
}

# tiling: see apply_tiling
# laz: write LAZ instead of LAS
classify_gnd_csf <- function(in_las_folder, out_folder, slope, class_threshold, cloth_resolution, rigidness,rprocesses,rest,free_mem,tiling = "auto", skip_existing = FALSE,
                             laz = FALSE) {
    library(lidR)
    library(future)
    library(RCSF)

    print("loading LiDAR Data")
    on.exit(reset_plan(), add = TRUE)
    suffix <- csf_output_suffix(class_threshold, cloth_resolution, rigidness)
    check_output_format(out_folder, suffix, laz)

    ctg <- read_catalog(in_las_folder, filter = '-drop_class 7 -drop_overlap')
    cat(sprintf("R_PROGRESS:%d\n",round(0.2 * 100)))
    flush.console()

    ctg <- apply_tiling(ctg, tiling, rprocesses, free_mem, paste0(out_folder, "/{*}", suffix),
                        buffer = 20, skip_existing = skip_existing)
    opt_laz_compression(ctg) <- isTRUE(laz)
    ext <- if (isTRUE(laz)) ".laz" else ".las"
    ctg <- select_tiles(ctg, skip_existing, function(save) paste0(save, ext))
    gnd_csf <- csf(slope, class_threshold = class_threshold, cloth_resolution = cloth_resolution, rigidness = rigidness, iterations = 500, time_step = 0.65)
    print("Classify ground start....")
    cat(sprintf("R_PROGRESS:%d\n",round(0.5 * 100)))
    flush.console()
    if (rest == TRUE) {suppressMessages({
    c_ctg <- catalog_run(ctg, function(ctg) classify_ground(ctg, gnd_csf))})
    }
    else{c_ctg <- catalog_run(ctg, function(ctg) classify_ground(ctg, gnd_csf))}
    cat(sprintf("R_PROGRESS:%d\n",round(0.99 * 100)))
    flush.console()
}
############################################################################################
# Whether any point of `class` lies in the densest cells of a file's .lax spatial index (built if
# missing). LASlib reads only the points of those cells, so the file is not scanned.
probe_class_in_index <- function(f, keep, n_cells = 3) {
    ensure_lax(f)
    cells <- lax_cells(f)
    for (k in head(order(-cells$pts), n_cells)) {
        inside <- sprintf("-inside %.2f %.2f %.2f %.2f", cells$xmin[k], cells$ymin[k],
                          cells$xmin[k] + cells$w[k], cells$ymin[k] + cells$h[k])
        las <- suppressWarnings(readLAS(f, select = "c", filter = paste(keep, inside)))
        if (!is.empty(las)) return(TRUE)
    }
    FALSE
}

# Whether the points of the folder are classified with `class`, as a one-element list (TRUE or
# FALSE). Tiles cut by density can hold a few points at the edge of the data or over water with
# none of the class although the data is classified (a 1051-point CSF output tile had no ground),
# and the tools read such a tile's class points from its neighbours' buffer, so the data counts
# as classified when the files without the class hold at most 1% of its points. Only points of
# `class` are read, as loading every point of a large file takes more memory than classifying it.
# Each file is first probed in a few cells of its spatial index and is read in full only if the
# probes find none, as reading the class points of every file scans all the data (~9 min for
# 122 CSF output tiles of 500 MB). The files are checked smallest first and the check stops once
# the files without the class pass 1% of the points: on unclassified data it reads a few small
# files in full, not every file (118 GB of LAZ, ~80 min on one core).
detect_class <- function(in_las_folder,class)
{
    library(lidR)
    ctg <- read_catalog(in_las_folder)
    keep <- paste("-keep_class", class)
    # Index every file at once, as the tools that call this go on to index them all anyway, so
    # the files are reported in one message instead of one large file at a time
    ensure_lax(ctg@data$filename)
    print(paste0("Checking that the LiDAR data has points of class ", class, "..."))

    has_class <- function(f) {
        found <- tryCatch(probe_class_in_index(f, keep), error = function(e) {
            print(paste0("Warning! Could not probe ", basename(f), " through a spatial index (",
                         conditionMessage(e), "); reading the whole file instead."))
            FALSE
        })
        if (found) return(TRUE)
        las <- suppressWarnings(readLAS(f, select = "c", filter = keep))
        !is.empty(las)
    }
    files <- ctg@data$filename
    n_points <- as.numeric(ctg@data$Number.of.point.records)
    allowed <- 0.01 * sum(n_points)
    missing <- 0
    for (i in order(file.size(files))) {
        if (has_class(files[i])) next
        missing <- missing + 1
        allowed <- allowed - n_points[i]
        if (allowed < 0) return(list(FALSE))
    }
    if (missing > 0)
        print(paste0("Note: ", missing, " small file(s) have no points of class ", class,
                     ", e.g. at the edge of the data or over water; their neighbours' are used."))
    list(TRUE)
}

############################################################################################
# Seismic line disturbance analysis
# Adapted from the analysis script of Chan, Dabros & McDermid (2026), "Microtopographic and
# Hydrological Response to Repeated Seismic Line Disturbance in a Boreal Fen of Northern
# Alberta, Canada", Forests 17, 489. Compares elevation, hummock cover, depth-to-water and
# surface water on seismic line segments against the adjacent matrix segments, by
# disturbance class. Uses only terra and ggplot2; the statistical tests are base R.
############################################################################################

# Brown-Forsythe test for equality of group means under unequal variances.
# Same statistic as onewaytests::bf.test, which the published analysis script uses.
bf_means_test <- function(y, g) {
    ok <- !is.na(y) & !is.na(g)
    y <- y[ok]
    g <- droplevels(as.factor(g[ok]))
    n <- tapply(y, g, length)
    m <- tapply(y, g, mean)
    v <- tapply(y, g, var)
    N <- sum(n)
    w <- (1 - n / N) * v
    stat <- sum(n * (m - sum(n * m) / N)^2) / sum(w)
    df1 <- nlevels(g) - 1
    df2 <- 1 / sum((w / sum(w))^2 / (n - 1))
    list(statistic = unname(stat), df1 = df1, df2 = unname(df2),
         p.value = unname(pf(stat, df1, df2, lower.tail = FALSE)))
}

# Pairwise tests between all class pairs, BH-adjusted. test_fun(y, g) returns a p-value.
pairwise_p <- function(y, g, test_fun) {
    pairs <- t(combn(levels(g), 2))
    p <- apply(pairs, 1, function(pr) {
        idx <- g %in% pr
        test_fun(y[idx], droplevels(g[idx]))
    })
    data.frame(group1 = pairs[, 1], group2 = pairs[, 2], p_value = p,
               p_adjusted = p.adjust(p, method = "BH"), stringsAsFactors = FALSE)
}

# Compact letter display: groups sharing a letter do not differ significantly.
# Insert-absorb algorithm; letters are assigned in class order.
group_letters <- function(levs, pairs, alpha, uppercase = TRUE) {
    cols <- list(levs)
    sig <- pairs[!is.na(pairs$p_adjusted) & pairs$p_adjusted < alpha, , drop = FALSE]
    for (k in seq_len(nrow(sig))) {
        a <- sig$group1[k]
        b <- sig$group2[k]
        split_cols <- list()
        for (col in cols) {
            if (a %in% col && b %in% col) {
                split_cols <- c(split_cols, list(setdiff(col, a)), list(setdiff(col, b)))
            } else {
                split_cols <- c(split_cols, list(col))
            }
        }
        # Absorb columns contained in another column (or repeating an earlier one)
        keep <- vapply(seq_along(split_cols), function(i) {
            !any(vapply(seq_along(split_cols), function(j) {
                j != i && all(split_cols[[i]] %in% split_cols[[j]]) &&
                    (length(split_cols[[j]]) > length(split_cols[[i]]) || j < i)
            }, logical(1)))
        }, logical(1))
        cols <- split_cols[keep]
    }
    cols <- cols[order(vapply(cols, function(col) min(match(col, levs)), numeric(1)))]
    abc <- (if (uppercase) LETTERS else letters)[seq_along(cols)]
    vapply(levs, function(lv) {
        paste(abc[vapply(cols, function(col) lv %in% col, logical(1))], collapse = "")
    }, character(1))
}

seismic_line_analysis <- function(segments_path, segments_layer, dtm_path, microform_path,
                                  dtw_path, out_folder, alpha) {
    library(terra)
    library(ggplot2)

    tables_dir <- file.path(out_folder, "tables")
    plots_dir <- file.path(out_folder, "plots")
    dir.create(tables_dir, showWarnings = FALSE, recursive = TRUE)
    dir.create(plots_dir, showWarnings = FALSE, recursive = TRUE)

    print("Reading input data...")
    segs <- if (nzchar(segments_layer)) vect(segments_path, layer = segments_layer) else vect(segments_path)
    missing_fields <- setdiff(c("new_id", "note", "Class"), names(segs))
    if (length(missing_fields) > 0) {
        stop("Segment layer is missing field(s): ", paste(missing_fields, collapse = ", "),
             ". Expected new_id, note ('original' or 'matrix') and Class.")
    }
    bad_notes <- setdiff(unique(segs$note), c("original", "matrix"))
    if (length(bad_notes) > 0) {
        stop("Field 'note' must be 'original' (seismic line) or 'matrix'; found: ",
             paste(bad_notes, collapse = ", "))
    }

    dtm <- rast(dtm_path)
    microform <- rast(microform_path)
    has_dtw <- nzchar(dtw_path)
    dtw <- if (has_dtw) rast(dtw_path) else NULL
    if (!same.crs(segs, dtm)) {
        print("Projecting segments to the DTM's coordinate system...")
        segs <- project(segs, dtm)
    }

    # Class order and colours: the paper's three classes keep its order and palette
    known_colours <- c("New Disturbance" = "#A3FF73", "Old Disturbance" = "#F64A7D",
                       "Re-disturbance" = "#E79800")
    line_classes <- unique(segs$Class[segs$note == "original"])
    line_classes <- line_classes[!is.na(line_classes)]
    class_levels <- if (all(line_classes %in% names(known_colours))) {
        names(known_colours)[names(known_colours) %in% line_classes]
    } else {
        sort(line_classes)
    }
    if (length(class_levels) < 2) stop("At least two disturbance classes are needed in field 'Class'.")
    class_colours <- setNames(grDevices::hcl.colors(length(class_levels), "Dark 3"), class_levels)
    known <- intersect(class_levels, names(known_colours))
    class_colours[known] <- known_colours[known]

    # ---- Per-segment values (one terra::extract per raster) --------------------------------
    print(paste("Extracting raster values over", nrow(segs), "segments..."))
    seg_values <- function(r) {
        v <- terra::extract(r, segs)
        split(v[[2]], factor(v$ID, levels = seq_len(nrow(segs))))
    }
    seg_df <- data.frame(new_id = segs$new_id, note = segs$note, Class = segs$Class,
                         stringsAsFactors = FALSE)

    vals <- seg_values(dtm)
    seg_df$dtm_mean <- vapply(vals, mean, numeric(1), na.rm = TRUE)
    seg_df$dtm_median <- vapply(vals, median, numeric(1), na.rm = TRUE)
    seg_df$dtm_sd <- vapply(vals, sd, numeric(1), na.rm = TRUE)

    mf_vals <- seg_values(microform)
    count <- function(v, code) sum(v == code, na.rm = TRUE)
    n_hum <- vapply(mf_vals, count, numeric(1), code = 1)
    n_lawn <- vapply(mf_vals, count, numeric(1), code = 0)
    n_hol <- vapply(mf_vals, count, numeric(1), code = -1)
    n_cls <- n_hum + n_lawn + n_hol
    seg_df$hummock_prop <- n_hum / n_cls
    seg_df$lawn_prop <- n_lawn / n_cls
    seg_df$hollow_prop <- n_hol / n_cls

    if (has_dtw) {
        dtw_vals <- seg_values(dtw)
        # DTW is summarised over ground cells only; DTW == 0 marks surface water
        seg_df$dtw_mean <- vapply(dtw_vals, function(v) mean(v[v != 0], na.rm = TRUE), numeric(1))
        seg_df$dtw_median <- vapply(dtw_vals, function(v) median(v[v != 0], na.rm = TRUE), numeric(1))
        seg_df$water_prop <- vapply(dtw_vals, function(v) sum(v == 0, na.rm = TRUE) / length(v), numeric(1))
    }
    write.csv(seg_df, file.path(tables_dir, "segment_values.csv"), row.names = FALSE)

    # ---- Line-vs-matrix deviations ---------------------------------------------------------
    print("Computing line-vs-matrix deviations...")
    line_df <- seg_df[seg_df$note == "original" & !is.na(seg_df$Class), ]
    matrix_df <- seg_df[seg_df$note == "matrix", ]
    deviation <- function(col) {
        matrix_mean <- tapply(matrix_df[[col]], matrix_df$new_id, mean, na.rm = TRUE)
        line_df[[col]] - unname(matrix_mean[as.character(line_df$new_id)])
    }

    metrics <- list(
        dtm = list(col = "dtm_mean", ylab = bquote(Elev[Line] - Elev[Matrix] ~ "(m)")),
        hummock = list(col = "hummock_prop", ylab = bquote(Hum_Prop[Line] - Hum_Prop[Matrix]))
    )
    if (has_dtw) {
        metrics$dtw <- list(col = "dtw_mean", ylab = bquote(DTW[Line] - DTW[Matrix] ~ "(m)"))
        metrics$surfacewater <- list(col = "water_prop", ylab = bquote(SW_Prop[Line] - SW_Prop[Matrix]))
    }

    dev_df <- line_df[, c("new_id", "Class")]
    for (m in names(metrics)) dev_df[[paste0(m, "_deviation")]] <- deviation(metrics[[m]]$col)
    write.csv(dev_df, file.path(tables_dir, "segment_deviations.csv"), row.names = FALSE)

    violin_theme <- theme(
        axis.text.x = element_text(angle = 45, vjust = 1, hjust = 1, colour = "black"),
        axis.text.y = element_text(colour = "black"),
        legend.position = "none",
        panel.background = element_rect(fill = "gray99", colour = "black"),
        panel.grid.major = element_line(linewidth = 0.1, colour = "gray70"),
        panel.grid.minor = element_blank())

    # ---- Summaries, tests and violin plots per metric --------------------------------------
    print("Running statistical tests...")
    for (m in names(metrics)) {
        y <- dev_df[[paste0(m, "_deviation")]]
        ok <- is.finite(y)
        y <- y[ok]
        g <- factor(dev_df$Class[ok], levels = class_levels)

        kw <- kruskal.test(y, g)
        wilcox_pairs <- pairwise_p(y, g, function(yy, gg) {
            suppressWarnings(wilcox.test(yy ~ gg)$p.value)
        })
        bf <- bf_means_test(y, g)
        bf_pairs <- pairwise_p(y, g, function(yy, gg) bf_means_test(yy, gg)$p.value)

        mean_groups <- group_letters(class_levels, wilcox_pairs, alpha, uppercase = TRUE)
        bf_groups <- group_letters(class_levels, bf_pairs, alpha, uppercase = FALSE)

        summary_df <- do.call(rbind, lapply(class_levels, function(cl) {
            v <- y[g == cl]
            data.frame(Class = cl, n = length(v), mean = mean(v), median = median(v),
                       min = min(v), max = max(v),
                       q25 = unname(quantile(v, 0.25)), q75 = unname(quantile(v, 0.75)),
                       sd = sd(v), var = var(v),
                       mean_group = mean_groups[[cl]], bf_group = bf_groups[[cl]],
                       stringsAsFactors = FALSE)
        }))
        summary_df <- cbind(attribute = m, summary_df)
        write.csv(summary_df, file.path(tables_dir, paste0(m, "_deviation_summary.csv")), row.names = FALSE)

        write.csv(cbind(attribute = m, KW_stat = unname(kw$statistic), KW_df = unname(kw$parameter),
                        KW_pval = kw$p.value,
                        setNames(wilcox_pairs, c("Wilcoxon_group1", "Wilcoxon_group2",
                                                 "Wilcoxon_pval", "Wilcoxon_pval_adj"))),
                  file.path(tables_dir, paste0(m, "_kruskal_wilcoxon.csv")), row.names = FALSE)
        write.csv(cbind(attribute = m, BF_stat = bf$statistic, BF_df1 = bf$df1, BF_df2 = bf$df2,
                        BF_pval = bf$p.value,
                        setNames(bf_pairs, c("BF_group1", "BF_group2", "BF_pval", "BF_pval_adj"))),
                  file.path(tables_dir, paste0(m, "_brown_forsythe.csv")), row.names = FALSE)

        print(paste0(m, " deviation by class:"))
        print(summary_df[, c("Class", "n", "mean", "sd", "mean_group", "bf_group")], row.names = FALSE)

        plot_df <- data.frame(Class = g, value = y)
        label_df <- data.frame(Class = factor(class_levels, levels = class_levels),
                               value = max(y) + 0.08 * diff(range(y)),
                               label = unname(mean_groups))
        violin <- ggplot(plot_df, aes(x = Class, y = value, fill = Class)) +
            geom_violin() +
            stat_summary(fun = mean, geom = "point", size = 2) +
            geom_text(data = label_df, aes(label = label), fontface = "bold", size = 4) +
            ylab(metrics[[m]]$ylab) +
            xlab("Disturbance Class") +
            scale_fill_manual(values = class_colours) +
            violin_theme
        ggsave(file.path(plots_dir, paste0(m, "_violin.png")), violin,
               width = 3.2, height = 4, scale = 0.8, bg = "white")
    }

    # ---- Class-level proportions and stacked bar plots -------------------------------------
    print("Creating class proportion plots...")
    bar_theme <- theme(
        axis.text.x = element_text(angle = 45, vjust = 1, hjust = 1, colour = "black"),
        axis.text.y = element_text(colour = "black"),
        panel.background = element_rect(fill = "gray99", colour = "black"),
        panel.grid.major = element_blank(),
        panel.grid.minor = element_blank())

    group_label <- ifelse(seg_df$note == "matrix", "Matrix", seg_df$Class)
    bar_levels <- c("Matrix", class_levels)

    # Cell-level proportions per class, pooled over its segments
    class_cells <- function(vals_list, cl) unlist(vals_list[which(group_label == cl)])
    mf_props <- do.call(rbind, lapply(bar_levels, function(cl) {
        v <- class_cells(mf_vals, cl)
        n <- length(v)
        data.frame(Class = cl, Hummock = sum(v == 1, na.rm = TRUE) / n,
                   Lawn = sum(v == 0, na.rm = TRUE) / n, Hollow = sum(v == -1, na.rm = TRUE) / n)
    }))
    write.csv(mf_props, file.path(tables_dir, "class_microform_proportions.csv"), row.names = FALSE)

    mf_long <- data.frame(
        Class = factor(rep(mf_props$Class, 3), levels = bar_levels),
        Microform = factor(rep(c("Hummock", "Lawn", "Hollow"), each = nrow(mf_props)),
                           levels = c("Hummock", "Lawn", "Hollow")),
        proportion = c(mf_props$Hummock, mf_props$Lawn, mf_props$Hollow))
    mf_bar <- ggplot(mf_long, aes(x = Class, y = proportion, fill = Microform)) +
        geom_col(width = 0.7) +
        geom_text(aes(label = round(proportion, 2), colour = Microform),
                  position = position_stack(vjust = 0.5), size = 3, fontface = "bold",
                  show.legend = FALSE) +
        scale_fill_manual(values = c(Hummock = "#FFE924", Lawn = "#21918D", Hollow = "#440054")) +
        scale_colour_manual(values = c(Hummock = "black", Lawn = "white", Hollow = "white")) +
        ylab("Proportion") + xlab("Disturbance Class") + bar_theme
    ggsave(file.path(plots_dir, "microform_barplot.png"), mf_bar,
           width = 4.5, height = 4, scale = 0.8, bg = "white")

    if (has_dtw) {
        sw_props <- do.call(rbind, lapply(bar_levels, function(cl) {
            v <- class_cells(dtw_vals, cl)
            water <- sum(v == 0, na.rm = TRUE) / length(v)
            data.frame(Class = cl, Water = water, NonWater = 1 - water)
        }))
        write.csv(sw_props, file.path(tables_dir, "class_surfacewater_proportions.csv"), row.names = FALSE)

        sw_long <- data.frame(
            Class = factor(rep(sw_props$Class, 2), levels = bar_levels),
            Cover = factor(rep(c("Non-Water", "Water"), each = nrow(sw_props)),
                           levels = c("Non-Water", "Water")),
            proportion = c(sw_props$NonWater, sw_props$Water))
        sw_bar <- ggplot(sw_long, aes(x = Class, y = proportion, fill = Cover)) +
            geom_col(width = 0.7) +
            geom_text(aes(label = round(proportion, 2)), position = position_stack(vjust = 0.5),
                      size = 3, fontface = "bold") +
            scale_fill_manual(values = c("Non-Water" = "grey77", Water = "cornflowerblue"),
                              name = "Cover Type") +
            ylab("Proportion") + xlab("Disturbance Class") + bar_theme
        ggsave(file.path(plots_dir, "surfacewater_barplot.png"), sw_bar,
               width = 4.5, height = 4, scale = 0.8, bg = "white")
    }

    print(paste("Tables saved to:", tables_dir))
    print(paste("Plots saved to:", plots_dir))
}

############################################################################################
# Surface water mapping
# Follows the surface water classification of Chan, Dabros & McDermid (2026), Forests 17, 489
# (section 2.4): random training points in labelled polygons, an rpart decision tree on the
# orthomosaic's RGB values, a canopy height mask, and removal of small water patches.
############################################################################################
# Make a temporary folder inside out_folder and send every temporary write there instead of the
# system temp drive (heavy temp traffic there gets R killed by antivirus software): terra's temp
# files in this session, and TMPDIR/TMP/TEMP and GDAL's CPL_TMPDIR, which R worker processes
# started afterwards inherit. Returns the folder; call restore_temp_dir(it) when done, which
# restores the options and deletes the folder.
use_temp_dir <- function(out_folder, prefix) {
    dir <- normalizePath(tempfile(prefix, tmpdir = out_folder), winslash = "/", mustWork = FALSE)
    dir.create(dir, recursive = TRUE)
    vars <- c("TMPDIR", "TMP", "TEMP", "CPL_TMPDIR")
    attr(dir, "env") <- Sys.getenv(vars, unset = NA)
    attr(dir, "terra_tempdir") <- terra::terraOptions(print = FALSE)$tempdir
    do.call(Sys.setenv, as.list(setNames(rep(dir, length(vars)), vars)))
    terra::terraOptions(tempdir = dir)
    dir
}

restore_temp_dir <- function(dir) {
    terra::terraOptions(tempdir = attr(dir, "terra_tempdir"))
    env <- attr(dir, "env")
    for (v in names(env)) {
        if (is.na(env[[v]])) Sys.unsetenv(v) else do.call(Sys.setenv, setNames(list(env[[v]]), v))
    }
    gc()  # release raster file handles so Windows lets the files be deleted
    unlink(dir, recursive = TRUE)
    if (dir.exists(dir)) print(paste("Warning! Could not delete the temporary folder:", dir))
}

# Run fun(i, ...) with the arguments in args for tiles 1..n_tiles on `workers` R processes (in
# this session if 1) and return the results in tile order. The tiles run in batches (a multiple
# of the worker count, about 20 batches), with progress printed after each one in the GUI's
# format: a quoted PROGRESS_LABEL line and a %value line.
run_tiles <- function(fun, args, n_tiles, workers, label) {
    if (workers > 1) {
        # The workers start with one OpenMP thread, as their terra and gstat work uses none, and
        # R's BLAS (Intel MKL) commits ~0.2 GB per OpenMP thread, one per core by default, when
        # terra loads (see start_workers)
        old <- Sys.getenv("OMP_NUM_THREADS", unset = NA)
        Sys.setenv(OMP_NUM_THREADS = 1)
        cl <- parallel::makeCluster(workers)
        if (is.na(old)) Sys.unsetenv("OMP_NUM_THREADS") else Sys.setenv(OMP_NUM_THREADS = old)
        on.exit(parallel::stopCluster(cl))
        parallel::clusterCall(cl, function(lib) .libPaths(lib), .libPaths())
    }
    batch <- workers * ceiling(n_tiles / workers / 20)
    results <- vector("list", n_tiles)
    for (start in seq(1, n_tiles, by = batch)) {
        ids <- start:min(start + batch - 1, n_tiles)
        results[ids] <- if (workers > 1) {
            do.call(parallel::parLapplyLB, c(list(cl = cl, X = ids, fun = fun), args))
        } else {
            do.call(lapply, c(list(X = ids, FUN = fun), args))
        }
        cat(sprintf(' "PROGRESS_LABEL %s %d of %d" \n', label, max(ids), n_tiles))
        cat(sprintf(" %%%s \n", round(100 * max(ids) / n_tiles, 1)))
        flush.console()
    }
    results
}

# Classify cells (rows of an n x 3 red, green, blue matrix) with the decision tree's lookup table:
# 1 water, 0 other, NA where a band is NA. See "Lookup table" in surface_water_map.
water_lut_lookup <- function(rgb, lut, breaks) {
    idx <- integer(nrow(rgb))
    stride <- 1L
    for (b in 1:3) {
        idx <- idx + stride * findInterval(rgb[, b], breaks[[b]])
        stride <- stride * (length(breaks[[b]]) + 1L)
    }
    lut[idx + 1L]
}

# Classify one tile of the orthomosaic (water 1, other 0), mask it with the CHM and remove small
# water patches, then write the tile without its buffer. Runs in a worker process, so it opens
# its rasters from file paths and gets every function it needs as an argument. The tile is held
# as plain vectors, so its memory use is set by tile_size.
surface_water_tile <- function(i, tiles, ortho_path, lut, breaks, lookup, tall_path,
                               min_patch_area, tile_size, buffer, tile_dir, memfrac) {
    library(terra)
    # Share the memory between workers and keep terra's temporary files in tile_dir, which
    # surface_water_map removes; restore the options for the calling session afterwards
    opts <- terraOptions(print = FALSE)
    on.exit(terraOptions(memfrac = opts$memfrac, tempdir = opts$tempdir, progress = opts$progress))
    terraOptions(memfrac = memfrac, tempdir = tile_dir, progress = 0)

    ortho <- rast(ortho_path, lyrs = 1:3)
    rx <- res(ortho)[1]
    ry <- res(ortho)[2]
    grid_of <- function(r0, r1, c0, c1) {
        rast(nrows = r1 - r0 + 1, ncols = c1 - c0 + 1, crs = crs(ortho),
             extent = ext(xFromCol(ortho, c0) - rx / 2, xFromCol(ortho, c1) + rx / 2,
                          yFromRow(ortho, r1) - ry / 2, yFromRow(ortho, r0) + ry / 2))
    }
    r0 <- tiles$row[i]
    c0 <- tiles$col[i]
    r1 <- min(r0 + tile_size - 1, nrow(ortho))
    c1 <- min(c0 + tile_size - 1, ncol(ortho))
    br0 <- max(1, r0 - buffer)
    br1 <- min(nrow(ortho), r1 + buffer)
    bc0 <- max(1, c0 - buffer)
    bc1 <- min(ncol(ortho), c1 + buffer)
    grid <- grid_of(br0, br1, bc0, bc1)

    # Read only the buffered window of the orthomosaic; values come row by row
    readStart(ortho)
    rgb <- readValues(ortho, row = br0, nrows = br1 - br0 + 1, col = bc0, ncols = bc1 - bc0 + 1,
                      mat = TRUE)
    readStop(ortho)
    water <- lookup(rgb, lut, breaks)
    rm(rgb)

    # Cells under canopy taller than max_canopy_height cannot be water; tall_path is the canopy
    # mask prepared once by surface_water_map (this also sets cells without orthomosaic values
    # to 0, so the step is skipped only for all-dry tiles)
    if (nzchar(tall_path) && any(is.na(water) | water == 1L)) {
        tall <- values(resample(rast(tall_path), grid, method = "near"), mat = FALSE)
        water[!is.na(tall) & tall == 1] <- 0L
        rm(tall)
    }

    # Remove water patches smaller than min_patch_area (m2)
    if (min_patch_area > 0 && any(water == 1L, na.rm = TRUE)) {
        patch_ids <- values(patches(setValues(grid, water), directions = 8, zeroAsNA = TRUE),
                            mat = FALSE)
        in_patch <- which(!is.na(patch_ids))
        sizes <- tabulate(patch_ids[in_patch])
        small <- in_patch[sizes[patch_ids[in_patch]] * rx * ry < min_patch_area]
        water[small] <- 0L
        rm(patch_ids, in_patch, small)
    }

    # Drop the buffer: keep the tile's own rows and columns
    keep_rows <- (r0 - br0) + seq_len(r1 - r0 + 1)
    keep_cols <- (c0 - bc0) + seq_len(c1 - c0 + 1)
    keep <- as.vector(outer(keep_cols, (keep_rows - 1) * (bc1 - bc0 + 1), "+"))
    water <- water[keep]

    out <- file.path(tile_dir, sprintf("tile_%05d.tif", i))
    writeRaster(setValues(grid_of(r0, r1, c0, c1), water), out, datatype = "INT1U", overwrite = TRUE)
    list(file = out, water = sum(water == 1L, na.rm = TRUE), valid = sum(!is.na(water)))
}

surface_water_map <- function(ortho_path, training_path, training_layer, chm_path,
                              max_canopy_height, min_patch_area, points_per_polygon, seed,
                              out_folder, tile_size = 2000, rprocesses = 1) {
    library(terra)
    library(rpart)

    dir.create(out_folder, showWarnings = FALSE, recursive = TRUE)
    tile_dir <- use_temp_dir(out_folder, "surface_water_temp_")
    on.exit(restore_temp_dir(tile_dir), add = TRUE)

    print("Reading input data...")
    ortho <- rast(ortho_path)
    if (nlyr(ortho) < 3) stop("The orthomosaic needs at least three bands (red, green, blue).")
    ortho <- ortho[[1:3]]
    names(ortho) <- c("red", "green", "blue")

    train <- if (nzchar(training_layer)) vect(training_path, layer = training_layer) else vect(training_path)
    if (!"class" %in% names(train)) {
        stop("Training polygons need a 'class' field, with 'water' for surface water polygons.")
    }
    train$class <- tolower(trimws(train$class))
    if (!"water" %in% train$class) stop("No training polygons have class 'water'.")
    if (length(unique(train$class)) < 2) stop("Training polygons need at least one class besides 'water'.")
    if (!same.crs(train, ortho)) train <- project(train, ortho)

    # ---- Training points: random points inside each polygon --------------------------------
    set.seed(seed)
    pts <- do.call(rbind, lapply(seq_len(nrow(train)), function(i) {
        p <- spatSample(train[i], points_per_polygon, method = "random")
        values(p) <- data.frame(class = rep(train$class[i], nrow(p)))
        p
    }))
    rgb_vals <- terra::extract(ortho, pts, ID = FALSE)
    samples <- data.frame(class = factor(pts$class), rgb_vals)
    samples <- samples[complete.cases(samples), ]
    print(paste("Training points per class:",
                paste(names(table(samples$class)), table(samples$class), sep = " = ", collapse = ", ")))

    # ---- Decision tree and 5-fold cross-validation ------------------------------------------
    model <- rpart(class ~ red + green + blue, data = samples, method = "class")
    if (nrow(model$frame) == 1) {
        print(paste0("Warning! The decision tree has no splits, so every cell gets the same class. ",
                     "Add training polygons or raise points_per_polygon (rpart needs at least ",
                     "20 points to split)."))
    }

    folds <- sample(rep(1:5, length.out = nrow(samples)))
    cv_pred <- factor(rep(NA, nrow(samples)), levels = levels(samples$class))
    for (k in 1:5) {
        fold_model <- rpart(class ~ red + green + blue, data = samples[folds != k, ], method = "class")
        cv_pred[folds == k] <- predict(fold_model, samples[folds == k, ], type = "class")
    }
    accuracy <- mean(cv_pred == samples$class)
    print(paste("5-fold cross-validation overall accuracy:", round(100 * accuracy, 1), "percent"))

    confusion <- as.data.frame.matrix(table(observed = samples$class, predicted = cv_pred))
    write.csv(cbind(observed = rownames(confusion), confusion),
              file.path(out_folder, "cv_confusion_matrix.csv"), row.names = FALSE)
    write.csv(data.frame(n_points = nrow(samples), cv_overall_accuracy = accuracy),
              file.path(out_folder, "cv_accuracy.csv"), row.names = FALSE)
    writeVector(pts, file.path(out_folder, "training_points.gpkg"), overwrite = TRUE)
    capture.output(print(model), file = file.path(out_folder, "decision_tree.txt"))

    # ---- Lookup table for the decision tree --------------------------------------------------
    # The tree only compares each band with its split values, so cells whose bands fall between
    # the same split values always get the same class. Classifying one value per interval gives a
    # small lookup table, and findInterval then classifies millions of cells far faster than
    # predict() on each cell, with the same result.
    bands <- c("red", "green", "blue")
    split_vals <- if (is.null(model$splits)) numeric(0) else model$splits[, "index"]
    split_vars <- if (is.null(model$splits)) character(0) else rownames(model$splits)
    breaks <- lapply(bands, function(b) sort(unique(split_vals[split_vars == b])))
    reps <- lapply(breaks, function(b) if (length(b)) c(b[1] - 1, b) else 0)
    names(reps) <- bands
    lut <- as.integer(predict(model, do.call(expand.grid, reps), type = "class") == "water")

    check <- rbind(samples[, bands], spatSample(ortho, 10000, method = "regular", na.rm = TRUE))
    if (!identical(water_lut_lookup(as.matrix(check), lut, breaks),
                   as.integer(predict(model, check, type = "class") == "water"))) {
        stop("The decision tree lookup table disagrees with predict(); please report this.")
    }

    # ---- Classify the orthomosaic in tiles ---------------------------------------------------
    # A water patch smaller than min_patch_area has fewer than min_patch_area / cell_area cells,
    # so it spans fewer rows and columns than that. With a buffer this wide, every small patch
    # touching a tile lies whole inside the buffered tile, and every patch cut by the buffer edge
    # keeps more cells than the limit, so per-tile patch removal matches a whole-raster run.
    cell_area <- prod(res(ortho))
    buffer <- if (min_patch_area > 0) ceiling(sqrt(min_patch_area / cell_area)) else 0
    tile_size <- max(1, as.integer(tile_size))
    tiles <- expand.grid(row = seq(1, nrow(ortho), by = tile_size),
                         col = seq(1, ncol(ortho), by = tile_size))
    workers <- max(1, min(as.integer(rprocesses), nrow(tiles)))
    if (buffer > tile_size) {
        print(paste0("Warning! Each tile reads a ", buffer, "-cell buffer for patch removal, more than ",
                     "the tile size of ", tile_size, " cells; a larger tile size reads less overlap."))
    }
    print(paste0("Classifying the orthomosaic in ", nrow(tiles), " tile(s) of ", tile_size, " x ",
                 tile_size, " cells with ", workers, " worker(s)..."))
    if (nzchar(chm_path)) print(paste("Masking cells with canopy height above", max_canopy_height, "m..."))
    if (min_patch_area > 0) print(paste("Removing water patches smaller than", min_patch_area, "m2..."))

    # Prepare the canopy mask once for all tiles: project the CHM to the orthomosaic's CRS if
    # needed, crop it, and threshold it at its own resolution into a small 0/1 raster (1 = canopy
    # taller than max_canopy_height). Each tile then only resamples this mask to its grid.
    tall_path <- ""
    if (nzchar(chm_path)) {
        chm <- rast(chm_path, lyrs = 1)
        if (!same.crs(chm, ortho)) chm <- project(chm, crs(ortho), method = "near")
        if (is.null(intersect(ext(chm), ext(ortho)))) {
            print("Warning! The CHM does not overlap the orthomosaic; no canopy mask is applied.")
        } else {
            chm <- crop(chm, ortho, snap = "out")
            tall_path <- file.path(tile_dir, "tall_canopy.tif")
            writeRaster(!is.na(chm) & chm > max_canopy_height, tall_path, datatype = "INT1U",
                        gdal = c("COMPRESS=DEFLATE", "TILED=YES"))
        }
        rm(chm)
    }

    tile_args <- list(tiles = tiles, ortho_path = ortho_path, lut = lut, breaks = breaks,
                      lookup = water_lut_lookup, tall_path = tall_path, min_patch_area = min_patch_area,
                      tile_size = tile_size, buffer = buffer, tile_dir = tile_dir,
                      memfrac = 0.6 / workers)
    results <- run_tiles(surface_water_tile, tile_args, nrow(tiles), workers, "Surface water tiles")

    out_file <- file.path(out_folder, "surface_water.tif")
    writeRaster(vrt(vapply(results, `[[`, "", "file")), out_file, datatype = "INT1U",
                overwrite = TRUE, names = "surface_water",
                gdal = c("COMPRESS=DEFLATE", "TILED=YES", "BIGTIFF=IF_SAFER"))
    water_cover <- sum(vapply(results, `[[`, 0, "water")) / max(1, sum(vapply(results, `[[`, 0, "valid")))
    # No "%" sign in messages: the GUI reads any "%" as a progress value
    print(paste("Surface water covers", round(100 * water_cover, 1), "percent of the classified area"))
    print(paste("Surface water raster saved to:", out_file))
}

############################################################################################
# Water table and depth-to-water (DTW)
# Follows Chan, Dabros & McDermid (2026), Forests 17, 489 (section 2.4), after Rahman et al.
# (2017): the DTM is masked to surface water, the minimum water elevation in each grid cell is
# kriged into a water table surface, and DTW = DTM - water table (0 on surface water).
############################################################################################
# Krige the water table at the cell centres of one tile of the kriging grid and write the tile.
# Each prediction uses only the nmax nearest water points, so tiles give the same values as
# kriging the whole grid at once. Cells marked 1 in skip_path (if given) are left NA. Runs in a
# worker process, so it opens its rasters from file paths and loads its own packages.
dtw_tile <- function(i, tiles, target_path, skip_path, obs, fitted_vgm, nmax, tile_size, tile_dir,
                     memfrac) {
    library(terra)
    library(gstat)
    opts <- terraOptions(print = FALSE)
    on.exit(terraOptions(memfrac = opts$memfrac, tempdir = opts$tempdir, progress = opts$progress))
    terraOptions(memfrac = memfrac, tempdir = tile_dir, progress = 0)

    target <- rast(target_path, lyrs = 1)
    r0 <- tiles$row[i]
    c0 <- tiles$col[i]
    r1 <- min(r0 + tile_size - 1, nrow(target))
    c1 <- min(c0 + tile_size - 1, ncol(target))
    nr <- r1 - r0 + 1
    nc <- c1 - c0 + 1
    rx <- res(target)[1]
    ry <- res(target)[2]
    grid <- rast(nrows = nr, ncols = nc, crs = crs(target),
                 extent = ext(xFromCol(target, c0) - rx / 2, xFromCol(target, c1) + rx / 2,
                              yFromRow(target, r1) - ry / 2, yFromRow(target, r0) + ry / 2))

    # Cell centres, row by row
    cells <- data.frame(x = rep(xFromCol(target, c0:c1), times = nr),
                        y = rep(yFromRow(target, r0:r1), each = nc))
    krige <- rep(TRUE, nrow(cells))
    if (nzchar(skip_path)) {
        skip <- rast(skip_path)
        readStart(skip)
        krige <- readValues(skip, row = r0, nrows = nr, col = c0, ncols = nc) == 0
        readStop(skip)
    }
    water_table <- rep(NA_real_, nrow(cells))
    if (any(krige)) {
        model <- gstat(formula = elev ~ 1, locations = ~x + y, data = obs, model = fitted_vgm, nmax = nmax)
        water_table[krige] <- predict(model, cells[krige, ], debug.level = 0)$var1.pred
    }

    out <- file.path(tile_dir, sprintf("water_table_%05d.tif", i))
    writeRaster(setValues(grid, water_table), out, datatype = "FLT8S", overwrite = TRUE)
    out
}

dtw_map <- function(dtm_path, water_path, mask_path, mask_layer, grid_size, nmax, vgm_model,
                    kriging_res, out_folder, tile_size = 1000, rprocesses = 1) {
    library(terra)
    library(gstat)

    dir.create(out_folder, showWarnings = FALSE, recursive = TRUE)
    tile_dir <- use_temp_dir(out_folder, "dtw_temp_")
    on.exit(restore_temp_dir(tile_dir), add = TRUE)

    print("Reading input data...")
    dtm <- rast(dtm_path)[[1]]
    names(dtm) <- "dtm"
    if (isTRUE(is.lonlat(dtm))) {
        stop("The DTM has a geographic (longitude/latitude) CRS, but the grid size and kriging cell ",
             "size are in metres. Project the DTM to a projected CRS first.")
    }
    water <- rast(water_path)[[1]]
    # Put the surface water raster on the DTM grid; "mode" keeps the majority class when the
    # water raster is finer than the DTM (e.g. a 2 cm orthomosaic classification)
    if (!compareGeom(water, dtm, stopOnError = FALSE)) {
        method <- if (res(water)[1] < res(dtm)[1]) "mode" else "near"
        print(paste0("Resampling the surface water raster to the DTM grid (", method, ")..."))
        water <- if (same.crs(water, dtm)) resample(water, dtm, method = method) else project(water, dtm, method = method)
    }
    is_water <- !is.na(water) & water == 1

    # Exclusion polygons, rasterized once on the DTM grid (1 = excluded); touches = TRUE matches
    # how mask() treats polygons
    excluded <- NULL
    if (nzchar(mask_path)) {
        exclude <- if (nzchar(mask_layer)) vect(mask_path, layer = mask_layer) else vect(mask_path)
        if (!same.crs(exclude, dtm)) exclude <- project(exclude, dtm)
        print(paste("Excluding", nrow(exclude), "mask polygon(s) from the analysis..."))
        excluded <- rasterize(exclude, dtm, field = 1, background = 0, touches = TRUE)
    }

    # ---- Water elevations: minimum per grid cell, at the grid cell centre ---------------------
    water_elev <- mask(dtm, is_water, maskvalues = FALSE)
    if (!is.null(excluded)) water_elev <- mask(water_elev, excluded, maskvalues = 1)
    fact <- max(1, round(grid_size / res(dtm)[1]))
    grid_min <- aggregate(water_elev, fact = fact, fun = "min", na.rm = TRUE)
    pts <- as.points(grid_min, na.rm = TRUE)
    names(pts) <- "elev"
    obs <- data.frame(crds(pts), elev = pts$elev)
    print(paste("Water elevation points:", nrow(obs), "grid cells of", fact * res(dtm)[1], "m contain surface water"))
    if (nrow(obs) < 10) stop("Too few grid cells contain surface water to krige a water table (need at least 10).")
    writeVector(pts, file.path(out_folder, "water_points.gpkg"), overwrite = TRUE)

    # ---- Variogram and ordinary kriging -------------------------------------------------------
    print(paste("Fitting the", vgm_model, "variogram..."))
    sample_vgm <- variogram(elev ~ 1, locations = ~x + y, data = obs)
    fitted_vgm <- tryCatch(
        fit.variogram(sample_vgm, vgm(vgm_model)),
        error = function(e) stop("Variogram fit failed for model '", vgm_model, "': ", conditionMessage(e),
                                 ". Try another variogram model."))
    if (isTRUE(attr(fitted_vgm, "singular"))) {
        print("Warning! The variogram fit is singular; check the fitted parameters or try another model.")
    }
    print(fitted_vgm)
    write.csv(as.data.frame(fitted_vgm)[, c("model", "psill", "range", "kappa")],
              file.path(out_folder, "variogram_model.csv"), row.names = FALSE)

    png(file.path(out_folder, "variogram.png"), width = 1200, height = 900, res = 200)
    plot(sample_vgm$dist, sample_vgm$gamma, pch = 19, xlab = "Distance (m)", ylab = "Semivariance",
         main = paste("Water elevation variogram:", vgm_model), ylim = c(0, max(sample_vgm$gamma) * 1.1))
    lines(variogramLine(fitted_vgm, maxdist = max(sample_vgm$dist)), col = "blue", lwd = 2)
    dev.off()

    model <- gstat(formula = elev ~ 1, locations = ~x + y, data = obs, model = fitted_vgm, nmax = nmax)

    # Leave-one-out cross-validation of the water table at the water points
    cv <- gstat.cv(model, nfold = nrow(obs), verbose = FALSE, debug.level = 0)
    cv_stats <- data.frame(n_points = nrow(obs), mae = mean(abs(cv$residual)),
                           rmse = sqrt(mean(cv$residual^2)))
    write.csv(cv_stats, file.path(out_folder, "water_table_cv.csv"), row.names = FALSE)
    print(paste0("Water table leave-one-out cross-validation: MAE = ", round(cv_stats$mae, 3),
                 " m, RMSE = ", round(cv_stats$rmse, 3), " m"))

    # ---- Krige the water table in parallel tiles ---------------------------------------------
    # On the DTM grid, cells without a DTM value or inside the exclusion polygons end up NA, so
    # they are not kriged. A coarser kriging grid is kriged in full, because the bilinear
    # resampling to the DTM also reads the cells next to them.
    on_dtm_grid <- !(kriging_res > res(dtm)[1])
    if (on_dtm_grid) {
        target <- dtm
        target_path <- dtm_path
        skip <- is.na(dtm)
        if (!is.null(excluded)) skip <- skip | excluded == 1
        skip_path <- file.path(tile_dir, "skip.tif")
        writeRaster(skip, skip_path, datatype = "INT1U")
        print(paste("Kriging on the DTM grid (", ncell(dtm), "cells)..."))
    } else {
        target <- aggregate(dtm, fact = round(kriging_res / res(dtm)[1]), fun = "mean", na.rm = TRUE)
        target_path <- file.path(tile_dir, "kriging_grid.tif")
        target <- writeRaster(target, target_path)
        skip_path <- ""
        print(paste("Kriging on a", res(target)[1], "m grid, then resampling bilinearly to the DTM..."))
    }

    tile_size <- max(1, as.integer(tile_size))
    tiles <- expand.grid(row = seq(1, nrow(target), by = tile_size),
                         col = seq(1, ncol(target), by = tile_size))
    workers <- max(1, min(as.integer(rprocesses), nrow(tiles)))
    print(paste0("Kriging in ", nrow(tiles), " tile(s) of ", tile_size, " x ", tile_size,
                 " cells with ", workers, " worker(s)..."))
    tile_files <- run_tiles(dtw_tile, list(tiles = tiles, target_path = target_path,
                                           skip_path = skip_path, obs = obs, fitted_vgm = fitted_vgm,
                                           nmax = nmax, tile_size = tile_size, tile_dir = tile_dir,
                                           memfrac = 0.6 / workers),
                            nrow(tiles), workers, "Kriging tiles")
    water_table <- vrt(unlist(tile_files))
    ext(water_table) <- ext(target)  # drop rounding differences between the tile extents
    if (!on_dtm_grid) water_table <- resample(water_table, dtm, method = "bilinear")

    # ---- Outputs, one pass each ----------------------------------------------------------------
    # Water table: NA where the DTM is NA or excluded. DTW = DTM - water table, 0 on surface water
    # and where the water table is above ground, NA where excluded.
    layers <- c(dtm, water_table, is_water)
    if (!is.null(excluded)) layers <- c(layers, excluded)
    water_table_values <- function(v) {
        wt <- v[, 2]
        wt[is.na(v[, 1])] <- NA
        if (ncol(v) > 3) wt[v[, 4] == 1] <- NA
        wt
    }
    dtw_values <- function(v) {
        wt <- v[, 2]
        wt[is.na(v[, 1])] <- NA
        dtw <- v[, 1] - wt
        dtw[!is.na(dtw) & dtw < 0] <- 0
        dtw[v[, 3] == 1] <- 0
        if (ncol(v) > 3) dtw[v[, 4] == 1] <- NA
        dtw
    }
    gdal <- c("COMPRESS=DEFLATE", "PREDICTOR=3", "TILED=YES", "BIGTIFF=IF_SAFER")
    app(layers, water_table_values, filename = file.path(out_folder, "water_table.tif"),
        overwrite = TRUE, wopt = list(names = "water_table", datatype = "FLT4S", gdal = gdal))
    dtw <- app(layers, dtw_values, filename = file.path(out_folder, "dtw.tif"),
               overwrite = TRUE, wopt = list(names = "dtw", datatype = "FLT4S", gdal = gdal))
    stats <- global(dtw, c("mean", "max"), na.rm = TRUE)
    print(paste0("DTW: mean = ", round(stats[1, "mean"], 3), " m, max = ", round(stats[1, "max"], 3), " m"))
    print(paste("Water table and DTW rasters saved to:", out_folder))
}
###############################################################################################################
# tiling: see apply_tiling
normalized_lidar_knnidw <- function(in_las_folder, out_folder, rprocesses, free_mem, tiling = "auto", skip_existing = FALSE,
                                    buffer = 30, laz = FALSE) {

    library(lidR)
    library(future)

    on.exit(reset_plan(), add = TRUE)

    #read Las file and drop any noise from the point cloud
    check_output_format(out_folder, "^n_.+", laz)
    ctg <- read_catalog(in_las_folder, filter = '-drop_class 7')
    cat(sprintf("R_PROGRESS:%d\n",20))
    flush.console()
    ctg <- apply_tiling(ctg, tiling, rprocesses, free_mem, paste0(out_folder, "/n_{*}"), buffer = buffer,
                        skip_existing = skip_existing)
    opt_laz_compression(ctg) <- isTRUE(laz)
    ext <- if (isTRUE(laz)) ".laz" else ".las"
    ctg <- select_tiles(ctg, skip_existing, function(save) paste0(save, ext))
    print("Normalize lidar data...")
    opt_progress(ctg) <- TRUE
    cat(sprintf("R_PROGRESS:%d\n",50))
    flush.console()
    n_las <- catalog_run(ctg, function(ctg) normalize_tiles(ctg, knnidw()))
    report_left_out_tiles(buffer)
    cat(sprintf("R_PROGRESS:%d\n",round(0.99 * 100)))
    flush.console()
    print("Normalize lidar data...Done")
    # reset R multisession back to default
    plan(sequential)
}

##########################################################################
# tiling: see apply_tiling
normalized_lidar_tin <- function(in_las_folder, out_folder, rprocesses, free_mem, tiling = "auto", skip_existing = FALSE,
                                 buffer = 30, laz = FALSE) {

    library(lidR)
    library(future)

    on.exit(reset_plan(), add = TRUE)

    #read Las file and drop any noise from the point cloud
    check_output_format(out_folder, "^n_.+", laz)
    ctg <- read_catalog(in_las_folder, filter = '-drop_class 7')
    cat(sprintf("R_PROGRESS:%d\n",round(0.2 * 100)))
    flush.console()
    ctg <- apply_tiling(ctg, tiling, rprocesses, free_mem, paste0(out_folder, "/n_{*}"), buffer = buffer,
                        skip_existing = skip_existing,
                        bytes_per_point = function(ctg) tin_bytes_per_point(ctg))
    opt_laz_compression(ctg) <- isTRUE(laz)
    ext <- if (isTRUE(laz)) ".laz" else ".las"
    ctg <- select_tiles(ctg, skip_existing, function(save) paste0(save, ext))
    print("Normalize lidar data...")
    opt_progress(ctg) <- TRUE
    cat(sprintf("R_PROGRESS:%d\n",round(0.5 * 100)))
    flush.console()
    n_las <- catalog_run(ctg, function(ctg) normalize_tiles(ctg, tin()))
    report_left_out_tiles(buffer)
    # reset R multisession back to default
    cat(sprintf("R_PROGRESS:%d\n",round(0.99 * 100)))
    flush.console()
    print("Normalize lidar data...Done")
    plan(sequential)
}

##########################################################################
# tiling: see apply_tiling
normalized_lidar_kriging <- function(in_las_folder, out_folder, rprocesses, free_mem, tiling = "auto", skip_existing = FALSE,
                                     buffer = 30, laz = FALSE) {

    library(lidR)
    library(future)

    on.exit(reset_plan(), add = TRUE)
    cat(sprintf("R_PROGRESS:%d\n",round(0.2 * 100)))
    flush.console()
    #read Las file and drop any noise from the point cloud
    check_output_format(out_folder, "^n_.+", laz)
    ctg <- read_catalog(in_las_folder, filter = '-drop_class 7')
    cat(sprintf("R_PROGRESS:%d\n",round(0.5 * 100)))
    flush.console()
    ctg <- apply_tiling(ctg, tiling, rprocesses, free_mem, paste0(out_folder, "/n_{*}"), buffer = buffer,
                        skip_existing = skip_existing)
    opt_laz_compression(ctg) <- isTRUE(laz)
    ext <- if (isTRUE(laz)) ".laz" else ".las"
    ctg <- select_tiles(ctg, skip_existing, function(save) paste0(save, ext))
    print("Normalize lidar data...")
    opt_progress(ctg) <- TRUE
    n_las <- catalog_run(ctg, function(ctg) normalize_tiles(ctg, kriging()))
    report_left_out_tiles(buffer)
    cat(sprintf("R_PROGRESS:%d\n",round(0.99 * 100)))
    flush.console()
    print("Normalize lidar data...Done")
    # reset R multisession back to default
    plan(sequential)
}
