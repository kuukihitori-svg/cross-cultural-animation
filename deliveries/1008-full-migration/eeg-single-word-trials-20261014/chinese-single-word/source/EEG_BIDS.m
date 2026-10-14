clc; clear all;

% Set base file paths  
eeg_file_base_path = 'xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx';  % Base folder path
output_bids_path = 'xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx';  % Output BIDS folder path

% Start EEGLAB
eeglab;

% Subject list
subjects = sprintfc('S%02d', 1:30);  % Subject IDs, S01 to S30

% Task metadata template
task_metadata_template = struct(...
    'SamplingFrequency', 1000, ...  % Sampling frequency in Hz
    'EEGReference', 'Cz', ...  % EEG reference electrode: average of all scalp electrodes
    'PowerLineFrequency', 50, ...  % Power line frequency in Hz
    'EEGChannelCount', 64, ...  % Number of EEG channels
    'EOGChannelCount', 0, ...  % Number of EOG channels (if any)
    'ECGChannelCount', 0, ...  % Number of ECG channels (0 if none)
    'EMGChannelCount', 0, ...  % Number of EMG channels (0 if none)
    'SoftwareFilters', struct('HighPass', 1, 'LowPass', 120), ...  % Software filter settings
    'Manufacturer', 'Curry');  % Data acquisition device manufacturer

% Subject information (using your data)
participants_info = table(...
    {'sub-S01'; 'sub-S02'; 'sub-S03'; 'sub-S04'; 'sub-S05'; 'sub-S06'; 'sub-S07'; 'sub-S08'; 'sub-S09'; 'sub-S10'; ...
    'sub-S11'; 'sub-S12'; 'sub-S13'; 'sub-S14'; 'sub-S15'; 'sub-S16'; 'sub-S17'; 'sub-S18'; 'sub-S19'; 'sub-S20'; ...
    'sub-S21'; 'sub-S22'; 'sub-S23'; 'sub-S24'; 'sub-S25'; 'sub-S26'; 'sub-S27'; 'sub-S28'; 'sub-S29'; 'sub-S30'}, ...
    [23; 25; 23; 22; 22; 23; 24; 23; 24; 22; 22; 24; 24; 24; 24; 24; 24; 22; 22; 17; 20; 20; 24; 17; 20; 18; 20; 17; 22; 22], ...
    {'male'; 'male'; 'male'; 'female'; 'male'; 'male'; 'male'; 'female'; 'male'; 'female'; 'female'; 'male'; 'male'; 'male'; 'male'; 'male'; 'female'; 'male'; 'female'; 'female'; 'male'; 'female'; 'female'; 'female'; 'female'; 'male'; 'female'; 'male'; 'female'; 'female'}, ...
    {'right-handed'; 'right-handed'; 'right-handed'; 'right-handed'; 'right-handed'; 'right-handed'; 'right-handed'; 'right-handed'; 'right-handed'; 'right-handed'; 'right-handed'; 'right-handed'; 'right-handed'; 'left-handed'; 'right-handed'; 'right-handed'; 'right-handed'; 'right-handed'; 'right-handed'; 'right-handed'; 'right-handed'; 'right-handed'; 'right-handed'; 'right-handed'; 'right-handed'; 'right-handed'; 'right-handed'; 'right-handed'; 'right-handed'; 'right-handed'}, ...
    'VariableNames', {'participant_id', 'age', 'sex', 'hand'});

% Create output directory
if ~exist(output_bids_path, 'dir')
    mkdir(output_bids_path);
end

% Loop through all subjects
for i = 1:length(subjects)
    subject_id = subjects{i};
    fprintf('Processing subject: %s\n', subject_id);

    % Create BIDS output path for each subject
    subject_bids_path = fullfile(output_bids_path, [subject_id]);

    % Ensure subject folder exists, create if not
    if ~exist(subject_bids_path, 'dir')
        mkdir(subject_bids_path);
    end

    % Process three task modes for each subject (overt speech, silent speech, imagined speech)
    task_names = {'overt speech', 'silent speech', 'imagined speech'};
    for run_num = 1:3
        % Get task name
        task_name = task_names{run_num};

        % Set EEG data file path (.cdt format)
        eeg_file_path = fullfile(eeg_file_base_path, '2.raw data', task_name, subject_id, 'EEG', [subject_id, '.cdt']);

        if exist(eeg_file_path, 'file')
            fprintf('Loading EEG data from: %s\n', eeg_file_path);

            % Read .cdt data file (via pop_loadcurry in EEGLAB)
            EEG = pop_loadcurry(eeg_file_path);  % Ensure EEGLAB toolbox is installed and supports pop_loadcurry

            % Create BIDS output path
            bids_path = fullfile(subject_bids_path, 'eeg', ...
                [subject_id, '_task-', task_name, '_eeg.raw']);

            % Ensure output folder exists
            [output_folder, ~, ~] = fileparts(bids_path);
            if ~exist(output_folder, 'dir')
                mkdir(output_folder);
            end

            % Save data in .edf format (EEGLAB supported format)
            try
                pop_writeeeg(EEG, bids_path, 'savenew', 'edf');
                fprintf('Saved EEG data for subject %s, run %d as %s\n', subject_id, run_num, bids_path);
            catch ME
                fprintf('Error saving EEG data for subject %s, run %d: %s\n', subject_id, run_num, ME.message);
                continue;
            end

            % Update task metadata
            task_metadata = task_metadata_template;
            task_metadata.TaskName = task_name;

            % Create task metadata JSON file
            task_json_file = fullfile(subject_bids_path, ['task-', task_name, '_eeg.json']);
            try
                fid = fopen(task_json_file, 'w');
                if fid == -1
                    error('Failed to open JSON file for writing: %s', task_json_file);
                end
                fprintf(fid, '%s\n', jsonencode(task_metadata));
                fclose(fid);
                fprintf('Saved task metadata JSON for subject %s, task %s\n', subject_id, task_name);
            catch ME
                fprintf('Error saving task metadata for subject %s, task %s: %s\n', subject_id, task_name, ME.message);
            end

            %% Create channels.tsv file
            % Extract channel names and types (all default to EEG)
            channel_names = {EEG.chanlocs.labels};  % Channel names
            channel_types = repmat({'EEG'}, length(channel_names), 1);  % Default channel type is EEG

            % Create table
            channels_info = table(channel_names', channel_types, 'VariableNames', {'name', 'type'});

            channels_file = fullfile(subject_bids_path, 'eeg', 'channels.tsv');
            try
                writetable(channels_info, channels_file, 'Delimiter', '\t', 'FileType', 'text');
                fprintf('Saved channels.tsv for subject %s, run %d\n', subject_id, run_num);
            catch ME
                fprintf('Error saving channels.tsv for subject %s, run %d: %s\n', subject_id, run_num, ME.message);
            end

            %% Create events.tsv file
            events_info = struct2table(EEG.event);
            events_info.onset = events_info.latency / EEG.srate;  % Convert to seconds
            events_info.duration = repmat(0, size(events_info, 1), 1);  % Assume duration is 0
            events_info = events_info(:, {'onset', 'duration', 'type'});

            events_file = fullfile(subject_bids_path, 'eeg', [subject_id, '_task-', task_name, '_events.tsv']);
            try
                writetable(events_info, events_file, 'Delimiter', '\t', 'FileType', 'text');
                fprintf('Saved events.tsv for subject %s, run %d\n', subject_id, run_num);
            catch ME
                fprintf('Error saving events.tsv for subject %s, run %d: %s\n', subject_id, run_num, ME.message);
            end

        else
            fprintf('EEG file not found for: %s\n', eeg_file_path);
        end
    end

    % Ensure participants directory exists
    participants_bids_path = fullfile(subject_bids_path, 'participants.tsv');
    if ~exist(subject_bids_path, 'dir')
        mkdir(subject_bids_path);
    end

    % Save participants.tsv file
    try
        writetable(participants_info, participants_bids_path, 'Delimiter', '\t', 'FileType', 'text');
        fprintf('Saved participants.tsv for subject %s\n', subject_id);
    catch ME
        fprintf('Error saving participants.tsv for subject %s: %s\n', subject_id, ME.message);
    end
end

% Print completion message
fprintf('All subjects have been processed and BIDS files are saved at: %s\n', output_bids_path);