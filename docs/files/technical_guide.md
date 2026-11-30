# Technical Guide

This section documents **how BERA Tools works internally**.

- Use the [User Guide](user_guide.md) for workflow and operations.
- Use the [Developer Guide](developer_guide.md) for contribution and setup.
- Use this Technical Guide for architecture, runtime flow, and algorithm design.

## What is covered

- **Architecture**: high-level modules and interactions
- **Execution pipeline**: input handling to output generation
- **Tool runtime model**: CLI/GUI call modes, argument composition, multiprocessing
- **Mapping tools**: per-tool method summaries, assumptions, edge cases
- **PC2Products (LiDAR) tools**: the Python wrappers, the R functions they call, how R is located,
  and how the tools run

## Reading order

1. [Algorithm Overview](technical/algorithm_overview.md)
2. Architecture pages
3. Mapping tools: the per-tool algorithm pages
4. PC2Products (LiDAR) tools: [PC2Products Tool Overview](https://beratool.github.io/beratools/pc2products/technical/pc2products_overview/),
   [How the PC2Products Tools Run](https://beratool.github.io/beratools/pc2products/technical/tool_behaviour/) and
   [How the LiDAR Tools Tile a Point Cloud](https://beratool.github.io/beratools/pc2products/technical/lidar_density_tiling/)
