clc
clear all
%% Define random sequence
% Define parameters
num_materials = 10; % Number of material types
repetitions = 75; % Repetitions per material
total_trials = num_materials * repetitions; % Total number of trials

% Generate material sequence
materials = repmat(1:num_materials, 1, repetitions);
hanzi_sequence = materials(randperm(total_trials));

% Ensure same material doesn't appear consecutively
for i = 2:total_trials
    while hanzi_sequence(i) == hanzi_sequence(i-1)
        hanzi_sequence(i:end) = hanzi_sequence(randperm(total_trials-i+1) + i-1);
    end
end

% Initialize parallel port
config_io;
Screen('Preference','SkipSyncTests', 1);% 1-Skip sync checks 0-Don't skip
Screens = Screen('Screens');
ScreenNum = max(Screens);
% Parallel port configuration
IP = hex2dec('3FF8');
TimingReady=TimingCheck(IP);
commandwindow
KbName('UnifyKeyNames');
Quit=KbName('ESCAPE');
res = [1360 760];

%% Set global parameters
delaytime=[0.1,0.5,85];
InitializePsychSound;
esc=KbName('ESCAPE');


sca;
Folder='ROOT_PATH';
% Specify folder path for Chinese character stimuli
stimuliFolder = 'ROOT_PATH_1';


try
     %% Initialization 
    HideCursor;
    
    % Open a black backgound window
    % w: window name, 0: display name, [0,0,0]: color, next [0,0,0]: position
    [w, wrect] = Screen('OpenWindow', ScreenNum, [0, 0, 0]);
    
    % Define the center coordinates
    [x_center, y_center] = RectCenter(wrect);
    
    % Measure the vertical refresh rate of the monitor 
    ifi = Screen('GetFlipInterval', w);
    
    % Text font and text color  
    Screen('TextFont', w, 'Simhei');
    Screen('TextSize', w, 65);
    
    % Define some keyboard keys
    KbName('UnifyKeyNames');
    esc_key = KbName('escape');
    
    % Load instruction fix end pictures
    exp_instruction0 = Screen('MakeTexture', w, imread('instruction\0.tif'));
    exp_instruction1 = Screen('MakeTexture', w, imread('instruction\1.tif'));
    exp_instruction2 = Screen('MakeTexture', w, imread('instruction\2.tif'));
    exp_instruction3 = Screen('MakeTexture', w, imread('instruction\3.tif'));

    exp_fix=Screen('MakeTexture', w, imread('instruction\fix.tif'));
    exp_end = Screen('MakeTexture', w, imread('instruction\end.tif'));
    
    hanzi_files = dir([stimuliFolder '*.png']); 
    %% Experiment start   
    % Display instruction0
    instruction0_time=10;
    for i = 1:round(instruction0_time/ ifi)
        Screen('DrawTexture', w, exp_instruction0, []);
        Screen('Flip', w);
    end

    % Display instruction3 
    instruction3_time=10;
    for i = 1:round(instruction3_time/ ifi)
        Screen('DrawTexture', w, exp_instruction3, []);
        Screen('Flip', w);
    end
    
   % Display trials
    for a=1:length(hanzi_sequence)
        % Stimulus presentation
        a_time=1;
        a_image=Screen('MakeTexture', w, imread(strcat(stimuliFolder,hanzi_files(hanzi_sequence(a)).name)));
        
        t=TriggerBox(); %% sEMG tag
        t.OutputEventData(hanzi_sequence(a)); % EEG tag (range 1~255)
        
        lptwrite(IP,hanzi_sequence(a));                       
        lptwrite(IP,0);
        
        for i = 1:round(a_time / ifi)
            Screen('DrawTexture', w, a_image, []);
            Screen('Flip', w);
        end
        % Fixation: 1500ms
        a_fix_time=1;
        for i = 1:round(a_fix_time/ ifi)
            Screen('DrawTexture', w, exp_fix, []);
            Screen('Flip', w);
        end
    end

    

    % Display end
    end_time=3;
    for i = 1:round(end_time / ifi)
        Screen('DrawTexture', w, exp_end, []);
        Screen('Flip', w);
    end
    
    sca;
    
    disp('trial Succeed!');
    
catch
    ShowCursor;
    sca;
    psychrethrow(psychlasterror);
end