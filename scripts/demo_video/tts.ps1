# Voice-over clips for the demo video, with the offline Windows voice (no internet, no account).
# Reads narration.json next to this script; writes out\voice\<id>.wav and out\durations.json.
Add-Type -AssemblyName System.Speech
$here = $PSScriptRoot
$out = Join-Path $here 'out'
New-Item -ItemType Directory -Force (Join-Path $out 'voice') | Out-Null
$items = Get-Content -Raw -Encoding UTF8 (Join-Path $here 'narration.json') | ConvertFrom-Json
$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(22050, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
$durations = [ordered]@{}
foreach ($it in $items) {
  $wav = Join-Path $out ("voice\" + $it.id + ".wav")
  $s = New-Object System.Speech.Synthesis.SpeechSynthesizer
  $s.SelectVoice('Microsoft Zira Desktop')
  $s.SetOutputToWaveFile($wav, $fmt)
  $s.Speak($it.text)
  $s.Dispose()
  $durations[$it.id] = [math]::Round(((Get-Item $wav).Length - 44) / (22050 * 2), 2)  # 16-bit mono PCM
}
$durations | ConvertTo-Json | Set-Content -Encoding UTF8 (Join-Path $out 'durations.json')
$durations
