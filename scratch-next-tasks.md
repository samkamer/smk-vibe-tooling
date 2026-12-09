# Remaining Tasks (Deferred)

## Priority: High

### 1. Build and Test Snap with New Changes
- **Description**: The current snap (`vibe-toolkit_1.0.0_amd64.snap`) is outdated and doesn't include:
  - Snap fixes for OpenCode db/config lookup (get_opencode_home() functions)
  - New recommend-models.py features (--optimize-for, --free-models-only)
- **Action**: Build new snap locally OR wait for GitHub release workflow to complete v1.0.1
- **How to test locally**:
  ```bash
  snapcraft --verbose
  snap install ./vibe-toolkit_1.0.1_amd64.snap --devmode
  vibe-toolkit.recommend-models --help  # Verify new flags appear
  ```
- **Expected Outcome**: 
  - Snap installs without errors
  - `vibe-toolkit.recommend-models --optimize-for optimal --top 5` works
  - `vibe-toolkit.recommend-models --free-models-only` works
  - OpenCode db lookup resolves to real user home, not snap home

### 2. Update snapcraft.yaml Version
- **Description**: Version is still set to '1.0.0' in snapcraft.yaml
- **Current**: `version: '1.0.0'` (line 2)
- **Should be**: `version: '1.0.1'` to match git tag and release
- **Note**: This should be updated before building new snap

### 3. Commit and Document Changes
- **Files Modified** (pending commit):
  - `opencode_config.py` - Added snap-aware path functions
  - `recommend-models.py` - Added --optimize-for and --free-models-only
  - `active_compute_time.py` - Uses snap-aware paths
  - `compare_opencode_runs.py` - Uses snap-aware paths
- **Commit message template**:
  ```
  feat: Add snap-aware config paths and recommend-models enhancements
  
  - Add get_opencode_home() / get_opencode_config_home() to handle SNAP_USER_COMMON
  - Implement --optimize-for {cheapest|balanced|optimal} strategy
  - Implement --free-models-only filter
  - Apply fixes to recommend-models.py, active_compute_time.py, compare_opencode_runs.py
  - All 89 tests passing
  ```

## Priority: Medium

### 4. Post-Release Verification
- **Description**: After v1.0.1 workflow completes and snap is published
- **Tasks**:
  - Download tar.gz release and verify structure
  - Run portability checks from multiple directories (per nextsessionplan.md lines 46-60)
  - Install snap from edge channel and test commands
  - Verify release notes render correctly on GitHub

### 5. Snap Testing Checklist
- [ ] Snap installs with `snap install vibe-toolkit`
- [ ] `vibe-toolkit.setup-vibe --help` works
- [ ] `vibe-toolkit.recommend-models --catalog-only --optimize-for optimal` works
- [ ] `vibe-toolkit.guard-project --dry-run` works (snap context)
- [ ] OpenCode session db lookup works (uses real home, not snap home)
- [ ] Commands work from non-project directories

## Notes

- GitHub Actions workflow (`v1.0.1` tag) is queued but hasn't started yet - investigate in separate task
- Snap version bump may need to happen before releasing, or can be done in a patch release
- Consider adding `--version` flag to toolkit scripts (noted as low priority in SPEC.md §22)
