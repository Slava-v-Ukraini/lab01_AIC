#!/bin/bash
echo "==> Запуск тесту з 1 користувачем..."
sudo docker run --rm --network host -e VUS=1 -e DURATION=5s -i grafana/k6 run - < k6/test.js

echo ""
echo "==> Запуск тесту з 5 користувачами..."
sudo docker run --rm --network host -e VUS=5 -e DURATION=5s -i grafana/k6 run - < k6/test.js
