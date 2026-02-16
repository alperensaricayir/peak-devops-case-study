# Test Komutları

## Temel Testler
```powershell
# Terminal'de çalıştır
python test_bot.py

# Sonuçları dosyaya kaydet
python test_bot.py > test_results.txt 2>&1
type test_results.txt
```

## Zor Testler
```powershell
# Terminal'de çalıştır
python difficult_test_bot.py

# Sonuçları dosyaya kaydet  
python difficult_test_bot.py > difficult_results.txt 2>&1
type difficult_results.txt
```

## Sadece Status Kodlarını Gör
```powershell
python test_bot.py 2>&1 | findstr "Status: Time:"
python difficult_test_bot.py 2>&1 | findstr "Status: Time:"
```

## GPU Kullanımını Kontrol Et
```powershell
docker logs 7ec2c0d26045_ollama-gpu | findstr "CUDA GPU"
docker exec 7ec2c0d26045_ollama-gpu nvidia-smi
```
