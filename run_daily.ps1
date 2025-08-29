# Daily data collection for Wipro reputation monitoring
$logDir = "$PSScriptRoot\logs"
$currentDate = Get-Date -Format "yyyy-MM-dd"
$logFile = "$logDir\wipro_reputation_${currentDate}.log"

# Create logs directory if it doesn't exist
if (-not (Test-Path $logDir)) {
    New-Item -ItemType Directory -Path $logDir | Out-Null
}

# Function to write logs
function Write-Log {
    param([string]$message)
    $timestamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    "[$timestamp] $message" | Tee-Object -FilePath $logFile -Append
}

Write-Log "Starting daily data collection for Wipro"

# Run the pipeline 3 times with delays
1..3 | ForEach-Object {
    $runNumber = $_
    Write-Log "Run $runNumber : Collecting data..."
    
    try {
        python pipeline.py 2>&1 | ForEach-Object { 
            Write-Log $_
        }
        Write-Log "Run $runNumber : Data collection successful"
    } catch {
        Write-Log "ERROR in Run $runNumber : $_"
    }
    
    # Add delay between runs if not the last run
    if ($runNumber -lt 3) {
        Write-Log "Waiting 30 seconds before next run..."
        Start-Sleep -Seconds 30
    }
}

# Generate summary
Write-Log "Generating daily summary..."
$summaryFile = "daily_summary_$(Get-Date -Format 'yyyyMMdd').txt"
python summarize.py --days 1 --risk 30 2>&1 | Tee-Object -FilePath $summaryFile
Write-Log "Daily summary saved to $summaryFile"

Write-Log "Daily data collection completed"
