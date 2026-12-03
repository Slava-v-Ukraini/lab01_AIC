terraform {
  required_providers {
    docker = {
      source  = "kreuzwerker/docker"
      version = "~> 4.2.0"
    }
  }
}

provider "docker" {}

# Кількість реплік HTTP-сервісу. 3 для weighted 5:1:1 (app-1=5, app-2=1, app-3=1).
variable "replica_count" {
  default = 3
}

# Дані PostgreSQL. Секрети НЕ комітити: передавати TF_VAR_postgres_password / -var.
variable "postgres_user" {
  default = "hr_user"
}

variable "postgres_password" {
  type = string
}

variable "postgres_db" {
  default = "hr_db"
}

# Образ API, зібраний заздалегідь: docker build -t <name> ais_lab01/api
variable "app_image" {
  default = "ais-lab01-api:lab3"
}

variable "api_release" {
  default = "v1"
}

resource "docker_network" "lab" {
  name = "ais-lab03"
}

resource "docker_image" "postgres" {
  name = "postgres:15-alpine"
}

resource "docker_image" "nginx" {
  name = "nginx:1.29.7-alpine"
}

resource "docker_volume" "db" {
  name = "ais-lab03-db"
}

resource "docker_container" "db" {
  name  = "ais-lab03-db"
  image = docker_image.postgres.image_id
  env = [
    "POSTGRES_DB=${var.postgres_db}",
    "POSTGRES_USER=${var.postgres_user}",
    "POSTGRES_PASSWORD=${var.postgres_password}",
  ]
  networks_advanced {
    name    = docker_network.lab.name
    aliases = ["db"]
  }
  volumes {
    volume_name    = docker_volume.db.name
    container_path = "/var/lib/postgresql/data"
  }
  # Ініціалізація схеми порожньої БД наявним schema.sql.
  volumes {
    host_path      = abspath("${path.module}/schema.sql")
    container_path = "/docker-entrypoint-initdb.d/schema.sql"
    read_only      = true
  }
  depends_on = [docker_volume.db]
}

resource "docker_container" "app" {
  count    = var.replica_count
  name     = "app-${count.index + 1}"
  hostname = "app-${count.index + 1}"
  image    = var.app_image
  env = [
    "DATABASE_URL=postgresql://${var.postgres_user}:${var.postgres_password}@db:5432/${var.postgres_db}",
    "RELEASE=${var.api_release}",
  ]
  networks_advanced {
    name    = docker_network.lab.name
    aliases = ["app", "app-${count.index + 1}"]
  }
  # Однакові ліміти ресурсів для ВСІХ реплік (kreuzwerker: memory у МБ).
  memory     = 256
  cpu_shares = 1024
  # Docker сам виставляє swap = 2×memory; фіксуємо явно, щоб plan був стабільним (0).
  memory_swap = 512
  depends_on  = [docker_container.db]
}

resource "docker_container" "proxy" {
  name  = "ais-lab03-proxy"
  image = docker_image.nginx.image_id
  networks_advanced {
    name = docker_network.lab.name
  }
  ports {
    internal = 80
    external = 8080
    ip       = "127.0.0.1"
  }
  depends_on = [docker_container.app]
}
