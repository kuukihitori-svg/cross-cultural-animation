 Project Overview

This project processes and analyzes multidimensional physiological signals, including EEG, sEMG and speech data, for research on overt, silent, and imagined speech. The codebase includes preprocessing, feature extraction, visualization, and quality assessment scripts for EEG, sEMG and speech data.

 
Setup Instructions

1. Prerequisites

Software Requirements
- MATLAB** (tested with R2021b and later versions)
- EEGLAB** toolbox (version 2021.1 or later) with plugins:
  - ICLabel (for automatic component classification)
  - CleanRawdata (for bad channel detection)
  - dipfit (for channel location handling)
- Python** (version 3.8 or later) with packages:
  - PyTorch (version 1.9+)
  - NumPy (version 1.21+)
  - SciPy (version 1.7+)
  - scikit-learn (version 1.0+)
- *Operating System: Tested on Windows 10/11 and Linux Ubuntu 18.04+

 Required MATLAB Toolboxes
- Signal Processing Toolbox
- Statistics and Machine Learning Toolbox
- Image Processing Toolbox (for spectrogram visualization)
- Wavelet Toolbox (optional, for time-frequency analysis)

 2. Installation

1. Clone or download this repository to your local machine.
2. Add the project directory and all subdirectories to your MATLAB path.
3. Ensure EEGLAB is properly installed and configured in MATLAB.
4. Install required Python packages:
   ```bash
   pip install torch numpy scipy scikit-learn
   ```

 3. Configuration

Before running any scripts, you must configure the root path for your local environment:

1. Open any MATLAB script in the project (e.g., `batchprocessing_speecheval.m`).
2. Locate the `ROOT_PATH` variable definition at the beginning of the file.
3. Modify this path to point to the root directory of this project on your local machine.

Example configurations:

- Windows:
  ```matlab
  ROOT_PATH = 'H:\博士阶段材料\博士课题相关\multidimensional physiological signals\';
  % or
  ROOT_PATH = 'C:\Users\YourUsername\Documents\multidimensional_physiological_signals\';
  ```

- macOS/Linux:
  ```matlab
  ROOT_PATH = '/Users/YourUsername/Projects/multidimensional_physiological_signals/';
  % or
  ROOT_PATH = '/home/yourusername/data/multidimensional_physiological_signals/';
  ```

4. Repeat this configuration for all scripts that process data (most scripts in the project).

 4. Data Organization

The code expects data to be organized in the following structure under the `ROOT_PATH`:

```
ROOT_PATH/
├── 2.raw data/
│   ├── overt speech/
│   │   ├── S01/
│   │   │   ├── EEG/
│   │   │   │   └── S01.cdt
│   │   │   ├── sEMG/
│   │   │   │   └── S01.emg (or other format)
│   │   │   └── speech/
│   │   │       └── S01.wav
│   │   ├── S02/
│   │   │   └── ...
│   │   └── ...
│   ├── silent speech/
│   │   └── ... (similar structure)
│   └── imagined speech/
│       └── ... (similar structure)
├── BIDS_Export/ (optional, for BIDS-formatted data)
├── quality_results/ (will be created automatically)
└── EEGNet_Classification/ (for deep learning classification)
    └── main.py
```

Step-by-Step Processing Pipeline

1. EEG Data Preprocessing
```matlab
 1. Run EEG preprocessing
pre_EEG;  % Output: S01-imagined-pre.set files in each subject's EEG folder

 2. Run ICA for artifact removal
ICA;      % Output: S01-imagined.set files with cleaned data

 3. Calculate power spectral density (optional)
psd_1;    % Output: Band-specific PSD files in PSD subfolder

 4. Calculate relative power
psd_rate; % Output: Relative power files in PSD subfolder

 5. Generate group averages
psd_average; % Output: Group-level average PSD files
```

 2. Speech Data Processing
```matlab
 1. Process audio recordings
recording; % Output: S01.mat files in speech folder

2. Associate speech data with EEG labels
label_get_recording; % Output: S01_recording.mat files with labeled speech data

 3. Generate spectrograms
Spectrogram_recording; % Output: Spectrogram images in Spectrogram subfolder

4. Evaluate speech quality
batchprocessing_speecheval; % Output: Quality scores and visualizations
```

3. BIDS Conversion (Optional)
```matlab
Convert to BIDS format
EEG_BIDS; % Output: BIDS-formatted data in BIDS_Export folder

 Read the BIDS structure
read_eegbids; % Output: EEG_BIDS_Structure.txt documentation
```

4. EEGNet Classification
After running the above scripts, prepare data for EEGNet classification:

1. Ensure MATLAB creates .mat files in `[ROOT_PATH]/overt_speech/EEG/` with the following structure:
   - `EEGmat`: EEG data matrix (trials × channels × timepoints)
   - `label`: Corresponding labels for each trial

2. Run the EEGNet classification:
   ```bash
   cd [ROOT_PATH]/EEGNet_Classification/
   python main.py
   ```

 Input/Output File Specifications

 Input Files
- EEG: `.cdt` files (Curry format) for each subject
- sEMG: Various formats (specify in your data acquisition system)
- Speech: `.wav` files for each subject

 Output Files and Locations

EEG Processing Outputs
- `[subject]/EEG/S0x-[mode]-pre.set` - Preprocessed EEG data (pre_EEG.m)
- `[subject]/EEG/S0x-[mode].set` - ICA-cleaned EEG data (ICA.m)
- `[subject]/EEG/PSD/` - Power spectral density results (psd_1.m, psd_rate.m)
- `[mode]/all-[mode]-[band]-正常频带_rate_mean.mat` - Group averages (psd_average.m)

Speech Processing Outputs
- `[subject]/speech/S0x.mat` - Processed speech data (recording.m)
- `[subject]/speech/S0x_recording.mat` - Labeled speech data (label_get_recording.m)
- `[subject]/speech/Spectrogram/` - Spectrogram images (Spectrogram_recording.m)
- `quality_results/` - Speech quality assessments (batchprocessing_speecheval.m)

BIDS Outputs
- `BIDS_Export/` - BIDS-formatted data and metadata (EEG_BIDS.m)
- `EEG_BIDS_Structure.txt` - BIDS structure documentation (read_eegbids.m)

Troubleshooting

Common Issues and Solutions

1. EEGLAB Channel Locations
   - Problem: Error loading channel locations
   - Solution: Ensure the standard location file is available at:
     `'D:\Program Files\MATLAB\R2021b\toolbox\eeglab2021.1\plugins\dipfit\standard_BESA\standard-10-5-cap385.elp'`
   - Alternative: Use EEGLAB's built-in channel location functions

2. Neuracle Data Import
   - Problem: Difficulty importing Neuracle .cdt files
   - Solution: Use the `loadcurry` function with appropriate parameters:
     ```matlab
     EEG = loadcurry(filename, 'KeepTriggerChannel', 'True', 'CurryLocations', 'False');
     ```

3. Memory Issues with Large Datasets
   - Problem: MATLAB runs out of memory during processing
   - Solution: 
     - Process subjects in smaller batches
     - Increase MATLAB's memory allocation (Preferences > General > Java Heap Memory)
     - Use the `pack` function to consolidate memory

4. Python-MATLAB Integration
   - Problem: Issues running Python scripts from MATLAB
   - Solution:
     - Ensure Python is accessible from MATLAB: `pyversion`
     - Set the correct Python path: `pyversion('/path/to/python')`
     - Install required Python packages in the MATLAB environment

5. Path Errors
   - Problem: Scripts cannot find required files
   - Solution:
     - Double-check `ROOT_PATH` configuration in each script
     - Ensure data is organized in the expected directory structure
     - Use `fullfile` for all path operations to ensure cross-platform compatibility

6. Missing Toolboxes
   - Problem: Functions not recognized
   - Solution:
     - Verify all required MATLAB toolboxes are installed (see Prerequisites)
     - Check EEGLAB and plugin installations

Getting Help

If you encounter issues:

1. Check that all prerequisites are installed
2. Verify the `ROOT_PATH` configuration in each script
3. Ensure the data is organized correctly
4. Consult the MATLAB documentation for specific error messages
5. For EEGLAB-specific issues, consult the EEGLAB documentation and wiki

License

This project is licensed for academic use. Please contact the authors for commercial licensing options.
