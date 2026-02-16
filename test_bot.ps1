# Test bot-service endpoints

Write-Host "Testing bot-service..." -ForegroundColor Cyan

# Test 1: Health check
Write-Host "`n1. Health Check:" -ForegroundColor Yellow
Invoke-RestMethod -Uri http://localhost:5003/health

# Test 2: Set tournament memory
Write-Host "`n2. Set tournament service memory to 1024mb:" -ForegroundColor Yellow
$body1 = '{"input":"set tournament service memory to 1024mb"}'
try {
    $result1 = Invoke-RestMethod -Uri http://localhost:5003/message -Method POST -ContentType "application/json" -Body $body1
    $result1 | ConvertTo-Json -Depth 10
} catch {
    Write-Host "Error: $_" -ForegroundColor Red
}

# Test 3: Lower CPU
Write-Host "`n3. Lower cpu limit of chat service to 80%:" -ForegroundColor Yellow
$body2 = '{"input":"lower cpu limit of chat service to 80%"}'
try {
    $result2 = Invoke-RestMethod -Uri http://localhost:5003/message -Method POST -ContentType "application/json" -Body $body2
    $result2 | ConvertTo-Json -Depth 10
} catch {
    Write-Host "Error: $_" -ForegroundColor Red
}

# Test 4: Set environment variable
Write-Host "`n4. Set GAME_NAME env to toyblast for matchmaking service:" -ForegroundColor Yellow
$body3 = '{"input":"set GAME_NAME env to toyblast for matchmaking service"}'
try {
    $result3 = Invoke-RestMethod -Uri http://localhost:5003/message -Method POST -ContentType "application/json" -Body $body3
    $result3 | ConvertTo-Json -Depth 10
} catch {
    Write-Host "Error: $_" -ForegroundColor Red
}

Write-Host "`nTests completed!" -ForegroundColor Green
