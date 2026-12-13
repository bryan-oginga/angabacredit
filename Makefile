DOCKER_COMPOSE := docker compose -f docker-compose.yml -p angaba

# Project paths
DOMAIN ?= angabalokolumcredit.com
PROJECT_DIR ?= /home/brian/angabacredit
REMOTE_USER := brian
REMOTE_HOST ?= 153.75.227.113

# Colors for output
RED := \033[0;31m
GREEN := \033[0;32m
YELLOW := \033[0;33m
BLUE := \033[0;36m
NC := \033[0m # No Color

.PHONY: help
.DEFAULT_GOAL := help

# ============================================================================
# Internal Helpers
# ============================================================================

LP_CONTAINERS := angaba_certbot angaba_db angaba_redis angaba_rabbitmq angaba_web \
	angaba_websocket angaba_migrate angaba_celery angaba_celery_critical \
	angaba_celery_insights angaba_celery_beat angaba_nginx angaba_pg_backup

_force-rm: ## Internal: force remove all named containers, then WAIT until Docker has really removed them
	@docker rm -f $(LP_CONTAINERS) 2>/dev/null || true
	@# "docker rm -f" can return while a container is still "marked for removal";
	@# starting the new set then fails ("container is marked for removal").
	@for i in $$(seq 1 30); do \
		left=$$(docker ps -aq $(foreach c,$(LP_CONTAINERS),--filter name=^$(c)$$)); \
		[ -z "$$left" ] && break; \
		echo "Waiting for old containers to be removed..."; sleep 2; \
	done

# ============================================================================
# Docker Operations
# ============================================================================

build: ## Build all containers
	@echo "$(GREEN)🔨 Building production containers...$(NC)"
	$(DOCKER_COMPOSE) build

build-no-cache: ## Build without cache
	@echo "$(GREEN)🔨 Building containers (no cache)...$(NC)"
	$(DOCKER_COMPOSE) build --no-cache

up: ## Start all services
	@echo "$(GREEN)🚀 Starting production services...$(NC)"
	$(DOCKER_COMPOSE) up -d
	@echo "$(GREEN)✅ Services started!$(NC)"
	@make ps

down: ## Stop all services (SAFE — never deletes volumes)
	@echo "$(YELLOW)⏹️  Stopping services...$(NC)"
	$(DOCKER_COMPOSE) down --remove-orphans
	@echo "$(GREEN)✅ Services stopped!$(NC)"

restart: ## Restart all services
	@echo "$(YELLOW)🔄 Restarting all services...$(NC)"
	$(DOCKER_COMPOSE) restart
	@echo "$(GREEN)✅ Services restarted!$(NC)"

ps: ## Show running containers
	@echo "$(BLUE)📊 Running containers:$(NC)"
	@$(DOCKER_COMPOSE) ps

stats: ## Show container resource usage
	@echo "$(BLUE)📊 Container statistics:$(NC)"
	@docker stats --no-stream

stop: ## Stop services without removing
	@echo "$(YELLOW)⏸️  Stopping services...$(NC)"
	$(DOCKER_COMPOSE) stop

start: ## Start stopped services
	@echo "$(GREEN)▶️  Starting services...$(NC)"
	$(DOCKER_COMPOSE) start

pull: _force-rm ## Pull latest code from GitHub and rebuild
	@echo "$(GREEN)⬇️  Pulling latest code from GitHub...$(NC)"
	git pull origin master
	@echo "$(GREEN)🔨 Rebuilding services...$(NC)"
	$(DOCKER_COMPOSE) down --remove-orphans
	$(DOCKER_COMPOSE) up -d --build
	@echo "$(GREEN)✅ Deployed successfully!$(NC)"


# ============================================================================
# Individual Service Management
# ============================================================================

restart-web: ## Restart web service
	@echo "$(YELLOW)🔄 Restarting web...$(NC)"
	$(DOCKER_COMPOSE) restart web

restart-celery: ## Restart celery worker
	@echo "$(YELLOW)🔄 Restarting celery...$(NC)"
	$(DOCKER_COMPOSE) restart celery

restart-beat: ## Restart celery beat
	@echo "$(YELLOW)🔄 Restarting celery beat...$(NC)"
	$(DOCKER_COMPOSE) restart celery-beat

restart-nginx: ## Restart nginx
	@echo "$(YELLOW)🔄 Restarting nginx...$(NC)"
	$(DOCKER_COMPOSE) restart nginx

# ============================================================================
# Rebuild Individual Services (USE THESE AFTER CODE CHANGES)
# ============================================================================

rebuild-web: ## Rebuild and restart web (for Django code changes)
	@echo "$(GREEN)🔨 Rebuilding web...$(NC)"
	$(DOCKER_COMPOSE) build migrate
	$(DOCKER_COMPOSE) up -d --no-deps web
	@echo "$(GREEN)✅ Web rebuilt and restarted!$(NC)"

rebuild-celery: ## Rebuild and restart celery (for task changes)
	@echo "$(GREEN)🔨 Rebuilding celery...$(NC)"
	$(DOCKER_COMPOSE) build migrate
	$(DOCKER_COMPOSE) up -d --no-deps celery
	@echo "$(GREEN)✅ Celery rebuilt and restarted!$(NC)"

rebuild-nginx: ## Rebuild and restart nginx (for nginx config changes)
	@echo "$(GREEN)🔨 Rebuilding nginx...$(NC)"
	$(DOCKER_COMPOSE) up -d --build --no-deps nginx
	@echo "$(GREEN)✅ Nginx rebuilt and restarted!$(NC)"

rebuild-backend: ## Rebuild web + celery + beat (for backend code changes)
	@echo "$(GREEN)🔨 Rebuilding all backend services...$(NC)"
	$(DOCKER_COMPOSE) build migrate
	$(DOCKER_COMPOSE) up -d --no-deps web celery celery-beat
	@echo "$(GREEN)✅ Backend services rebuilt!$(NC)"

rebuild-all: ## Rebuild all services: build while the site is still up, then swap (seconds of downtime)
	@echo "$(GREEN)🔨 Building images (site stays up)...$(NC)"
	@# One at a time: in parallel they push the 2 GB droplet into swap.
	COMPOSE_PARALLEL_LIMIT=1 $(DOCKER_COMPOSE) build
	@echo "$(GREEN)🔁 Swapping containers...$(NC)"
	$(DOCKER_COMPOSE) down --remove-orphans
	@$(MAKE) --no-print-directory _force-rm
	@# Retry once: if Docker still reports a container being removed, wait and start again.
	$(DOCKER_COMPOSE) up -d || (echo "Retrying start in 10s..." && sleep 10 && $(DOCKER_COMPOSE) up -d)
	@echo "$(GREEN)✅ All services rebuilt!$(NC)"

# ============================================================================
# Quick Deploy Commands (USE THESE AFTER PULLING CODE)
# ============================================================================

deploy-django: ## Quick deploy Django changes (settings, views, models)
	@echo "$(BLUE)🚀 Deploying Django changes...$(NC)"
	@echo "$(YELLOW)1/3 Rebuilding web...$(NC)"
	@$(DOCKER_COMPOSE) build migrate
	@$(DOCKER_COMPOSE) up -d --no-deps web
	@echo "$(YELLOW)2/3 Rebuilding celery...$(NC)"
	@$(DOCKER_COMPOSE) up -d --no-deps celery celery-beat
	@echo "$(YELLOW)3/3 Checking status...$(NC)"
	@make health-web
	@echo "$(GREEN)✅ Django deployment complete!$(NC)"

deploy-nginx: ## Deploy nginx config changes
	@echo "$(BLUE)🚀 Deploying nginx changes...$(NC)"
	@echo "$(YELLOW)Testing nginx config...$(NC)"
	@$(DOCKER_COMPOSE) exec nginx nginx -t || (echo "$(RED)❌ Nginx config invalid!$(NC)" && exit 1)
	@echo "$(YELLOW)Rebuilding nginx...$(NC)"
	@$(DOCKER_COMPOSE) up -d --build --no-deps nginx
	@echo "$(GREEN)✅ Nginx deployment complete!$(NC)"

deploy-portal: ## Deploy portal (React) changes — rebuilds nginx, which holds the portal build
	@echo "$(BLUE)🚀 Deploying portal...$(NC)"
	@$(DOCKER_COMPOSE) up -d --build --no-deps nginx
	@echo "$(GREEN)✅ Portal deployed: https://admin.$(DOMAIN) and https://clients.$(DOMAIN)$(NC)"
	@echo "Landing page changes are Django templates: use make deploy-django."

deploy-full: ## Full deployment (all services) — always backs up first
	@echo "$(BLUE)🚀 Full deployment starting...$(NC)"
	@echo "$(YELLOW)Backing up database...$(NC)"
	@make db-backup
	@echo "$(YELLOW)Tearing down old stack...$(NC)"
	$(DOCKER_COMPOSE) down --remove-orphans
	@echo "$(YELLOW)Rebuilding all services...$(NC)"
	$(DOCKER_COMPOSE) up -d --build
	@echo "$(YELLOW)Running migrations...$(NC)"
	@make migrate
	@echo "$(YELLOW)Collecting static files...$(NC)"
	@make collectstatic
	@echo "$(YELLOW)Health check...$(NC)"
	@sleep 10
	@make health
	@echo "$(GREEN)✅ Full deployment complete!$(NC)"

# ============================================================================
# Logs
# ============================================================================

logs: ## View all logs (tail 2500 lines)
	$(DOCKER_COMPOSE) logs -f | cat

logs-web: ## View web service logs
	$(DOCKER_COMPOSE) logs -f web | cat

logs-celery: ## View celery worker logs
	$(DOCKER_COMPOSE) logs -f celery | cat

logs-beat: ## View celery beat logs
	$(DOCKER_COMPOSE) logs -f celery-beat | cat

logs-nginx: ## View nginx logs
	$(DOCKER_COMPOSE) logs -f nginx | cat

logs-cerbot: ## View cerbot logs
	$(DOCKER_COMPOSE) logs -f certbot | cat

logs-db: ## View database logs
	$(DOCKER_COMPOSE) logs -f db | cat

logs-redis: ## View redis logs
	$(DOCKER_COMPOSE) logs -f redis | cat

logs-errors: ## Show only ERROR level logs
	$(DOCKER_COMPOSE) logs | grep -i error | cat

# ============================================================================
# Django Management
# ============================================================================

shell: ## Open Django shell
	@echo "$(BLUE)🐍 Opening Django shell...$(NC)"
	$(DOCKER_COMPOSE) exec web python manage.py shell

bash: ## Open bash in web container
	@echo "$(BLUE)💻 Opening bash shell...$(NC)"
	$(DOCKER_COMPOSE) exec web bash

makemigrations: ## Create new migrations
	@echo "$(GREEN)📝 Creating migrations...$(NC)"
	$(DOCKER_COMPOSE) exec web python manage.py makemigrations

migrate: ## Run all migrations
	@echo "$(GREEN)🔄 Running migrations...$(NC)"
	$(DOCKER_COMPOSE) exec web python manage.py migrate_schemas

migrate-shared: ## Run migrations for shared schema
	@echo "$(GREEN)🔄 Migrating shared schema...$(NC)"
	$(DOCKER_COMPOSE) exec web python manage.py migrate_schemas --shared

migrate-tenants: ## Run migrations for tenant schemas
	@echo "$(GREEN)🔄 Migrating tenant schemas...$(NC)"
	$(DOCKER_COMPOSE) exec web python manage.py migrate_schemas

showmigrations: ## Show migration status
	@echo "$(BLUE)📋 Migration status:$(NC)"
	$(DOCKER_COMPOSE) exec web python manage.py showmigrations

collectstatic: ## Collect static files
	@echo "$(GREEN)📦 Collecting static files...$(NC)"
	$(DOCKER_COMPOSE) exec web python manage.py collectstatic --noinput

createsuperuser: ## Create Django superuser (interactive)
	@echo "$(GREEN)👤 Creating superuser...$(NC)"
	$(DOCKER_COMPOSE) exec web python manage.py create_super_admin

test: ## Run Django tests
	@echo "$(BLUE)🧪 Running tests...$(NC)"
	$(DOCKER_COMPOSE) exec web python manage.py test

check: ## Check Django configuration
	@echo "$(BLUE)🔍 Checking Django configuration...$(NC)"
	$(DOCKER_COMPOSE) exec web python manage.py check

# ============================================================================
# Database Operations
# ============================================================================

dbshell: ## Open PostgreSQL shell
	@echo "$(BLUE)🗄️  Opening database shell...$(NC)"
	$(DOCKER_COMPOSE) exec db psql -U postgres -d angaba

db-backup: ## Backup database — validates dump before saving
	@echo "$(GREEN)💾 Backing up database...$(NC)"
	@mkdir -p ./backups
	@BACKUP_FILE="backups/angaba_$(shell date +%Y%m%d_%H%M%S).sql"; \
	TMPFILE="/tmp/angaba_manual_backup.sql"; \
	$(DOCKER_COMPOSE) exec -T db pg_dump -U postgres angaba > $$TMPFILE; \
	SIZE=$$(wc -c < $$TMPFILE); \
	if [ "$$SIZE" -lt 10000 ]; then \
		rm -f $$TMPFILE; \
		echo "$(RED)❌ Backup failed — dump too small ($$SIZE bytes). Database may not be ready.$(NC)"; \
		exit 1; \
	fi; \
	cp $$TMPFILE $$BACKUP_FILE; \
	rm -f $$TMPFILE; \
	echo "$(GREEN)✅ Backup saved: $$BACKUP_FILE ($$SIZE bytes)$(NC)"

db-restore: ## Restore database from backup (Usage: make db-restore FILE=backup.sql)
	@if [ -z "$(FILE)" ]; then \
		echo "$(RED)❌ Error: Please specify FILE=path/to/backup.sql$(NC)"; \
		exit 1; \
	fi
	@echo "$(YELLOW)⚠️  This will replace the current database!$(NC)"
	@read -p "Are you sure? Type 'yes' to confirm: " confirm && [ "$$confirm" = "yes" ] || exit 1
	@echo "$(GREEN)📥 Restoring database from $(FILE)...$(NC)"
	@cat $(FILE) | $(DOCKER_COMPOSE) exec -T db psql -U postgres angaba
	@echo "$(GREEN)✅ Database restored!$(NC)"

db-schemas: ## List all tenant schemas in the database
	@echo "$(BLUE)📋 Tenant schemas:$(NC)"
	@$(DOCKER_COMPOSE) exec db psql -U postgres -d angaba -c "\dn"

redis-cli: ## Open Redis CLI
	@echo "$(BLUE)🔴 Opening Redis CLI...$(NC)"
	$(DOCKER_COMPOSE) exec redis redis-cli

redis-flush: ## Flush all Redis data
	@echo "$(YELLOW)⚠️  This will delete all Redis data!$(NC)"
	@read -p "Are you sure? Type 'yes' to confirm: " confirm && [ "$$confirm" = "yes" ] || exit 1
	$(DOCKER_COMPOSE) exec redis redis-cli FLUSHALL
	@echo "$(GREEN)✅ Redis flushed!$(NC)"

# ============================================================================
# Cleanup — ⚠️  NEVER deletes database volumes
# ============================================================================

clean: ## Stop services and remove containers/images ONLY — never touches data volumes
	@echo "$(YELLOW)⚠️  This removes containers and images but NOT database data!$(NC)"
	@read -p "Are you sure? Type 'yes' to confirm: " confirm && [ "$$confirm" = "yes" ] || exit 1
	$(DOCKER_COMPOSE) down --rmi local --remove-orphans
	docker system prune -f
	@echo "$(GREEN)✅ Cleanup complete! Database data is safe in ./volumes/$(NC)"

clean-all-DANGEROUS: ## ☠️  DELETES EVERYTHING INCLUDING DATABASE — only for fresh dev setup
	@echo "$(RED)☠️  WARNING: This will permanently delete ALL data including the database!$(NC)"
	@echo "$(RED)There is NO recovery from this action.$(NC)"
	@read -p "Type 'DELETE ALL DATA' to confirm: " confirm && [ "$$confirm" = "DELETE ALL DATA" ] || exit 1
	$(DOCKER_COMPOSE) down -v --rmi local --remove-orphans
	docker system prune -af
	@echo "$(YELLOW)✅ Everything deleted. You will need to run make init to start fresh.$(NC)"

clean-pyc: ## Remove Python cache files
	@echo "$(GREEN)🧹 Cleaning Python cache files...$(NC)"
	@find backend -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	@find backend -type f -name "*.pyc" -delete 2>/dev/null || true
	@find backend -type f -name "*.pyo" -delete 2>/dev/null || true
	@echo "$(GREEN)✅ Python cache cleaned!$(NC)"

clean-migrations: ## Remove migration files (keeps __init__.py)
	@echo "$(YELLOW)⚠️  This will remove all migration files!$(NC)"
	@read -p "Are you sure? Type 'yes' to confirm: " confirm && [ "$$confirm" = "yes" ] || exit 1
	@echo "$(GREEN)🧹 Removing migration files...$(NC)"
	@find backend -path "*/migrations/*.py" -not -name "__init__.py" -delete 2>/dev/null || true
	@find backend -path "*/migrations/*.pyc" -delete 2>/dev/null || true
	@echo "$(GREEN)✅ Migration files removed!$(NC)"

prune: ## Remove unused Docker resources (keeps volumes safe)
	@echo "$(YELLOW)🧹 Pruning Docker system (volumes are safe)...$(NC)"
	docker system prune -af
	@echo "$(GREEN)✅ Docker system pruned!$(NC)"

# ============================================================================
# Health Checks
# ============================================================================

health: ## Check health of all services
	@echo "$(BLUE)🏥 Checking service health...$(NC)"
	@echo ""
	@echo "$(YELLOW)Container Status:$(NC)"
	@$(DOCKER_COMPOSE) ps
	@echo ""
	@echo "$(YELLOW)Database:$(NC)"
	@$(DOCKER_COMPOSE) exec -T db pg_isready -U postgres && echo "$(GREEN)✅ Database OK$(NC)" || echo "$(RED)❌ Database Down$(NC)"
	@echo ""
	@echo "$(YELLOW)Tenant Schemas:$(NC)"
	@$(DOCKER_COMPOSE) exec -T db psql -U postgres -d angaba -c "\dn" 2>/dev/null || echo "$(RED)❌ Cannot list schemas$(NC)"
	@echo ""
	@echo "$(YELLOW)Redis:$(NC)"
	@$(DOCKER_COMPOSE) exec -T redis redis-cli ping && echo "$(GREEN)✅ Redis OK$(NC)" || echo "$(RED)❌ Redis Down$(NC)"
	@echo ""
	@echo "$(YELLOW)Web Service:$(NC)"
	@curl -sf http://localhost:8000/health/ > /dev/null && echo "$(GREEN)✅ Web OK$(NC)" || echo "$(RED)❌ Web Down$(NC)"
	@echo ""
	@echo "$(YELLOW)Latest Backup:$(NC)"
	@LATEST=$$(ls -t ./backups/angaba_*.sql* 2>/dev/null | head -1); \
	if [ -z "$$LATEST" ]; then \
		echo "$(RED)❌ No backups found!$(NC)"; \
	else \
		SIZE=$$(wc -c < "$$LATEST"); \
		echo "  File: $$LATEST"; \
		echo "  Size: $$SIZE bytes"; \
		if [ "$$SIZE" -lt 10000 ]; then \
			echo "$(RED)❌ WARNING: Latest backup is suspiciously small!$(NC)"; \
		else \
			echo "$(GREEN)✅ Backup looks healthy$(NC)"; \
		fi \
	fi

health-web: ## Check web service health
	@curl -sf http://localhost:8000/health/ && echo "$(GREEN)✅ Web service is healthy$(NC)" || echo "$(RED)❌ Web service is down$(NC)"

# ============================================================================
# Initialization
# ============================================================================

init: ## First time production setup
	@echo "$(BLUE)╔═══════════════════════════════════════════════════════════╗$(NC)"
	@echo "$(BLUE)║          🚀 Initializing Lendpoint Production             ║$(NC)"
	@echo "$(BLUE)╚═══════════════════════════════════════════════════════════╝$(NC)"
	@echo ""
	@echo "$(YELLOW)1️⃣  Building containers...$(NC)"
	@$(MAKE) build
	@echo "$(YELLOW)2️⃣  Starting database and redis...$(NC)"
	@$(DOCKER_COMPOSE) up -d db redis
	@echo "$(YELLOW)3️⃣  Waiting for services...$(NC)"
	@sleep 10
	@echo "$(YELLOW)4️⃣  Creating migrations...$(NC)"
	@$(MAKE) makemigrations
	@echo "$(YELLOW)5️⃣  Running migrations...$(NC)"
	@$(MAKE) migrate
	@echo "$(YELLOW)6️⃣  Starting all services...$(NC)"
	@$(DOCKER_COMPOSE) up -d
	@echo ""
	@echo "$(GREEN)✅ Lendpoint is ready!$(NC)"
	@echo ""
	@echo "$(BLUE)Access points:$(NC)"

init-fresh: ## Fresh initialization — only use on a genuinely empty server
	@echo "$(RED)⚠️  This will remove existing data! Only use on a fresh server.$(NC)"
	@read -p "Continue? Type 'yes' to confirm: " confirm && [ "$$confirm" = "yes" ] || exit 1
	@$(MAKE) clean-all-DANGEROUS
	@$(MAKE) init

# ============================================================================
# Production Server Deployment (Remote)
# ============================================================================

deploy: ## Deploy to production server (always uses -p angaba project name)
	@echo "$(BLUE)🚀 Deploying to production...$(NC)"
	ssh $(REMOTE_USER)@$(REMOTE_HOST) "cd $(PROJECT_DIR) && \
		git pull origin master && \
		docker compose -f docker-compose.yml -p angaba down --remove-orphans && \
		docker rm -f angaba_certbot angaba_db angaba_redis angaba_rabbitmq \
			angaba_web angaba_celery angaba_celery_critical angaba_celery_beat \
			angaba_nginx angaba_pg_backup 2>/dev/null || true && \
		docker compose -f docker-compose.yml -p angaba up -d --build 2>&1 | tee deploy.log"
	@echo "$(GREEN)✅ Deployment complete!$(NC)"

GHCR := ghcr.io/bryan-oginga/angabacredit

deploy-images: ## Deploy images built by GitHub Actions: make deploy-images TAG=<commit sha>
	@test -n "$(TAG)" || (echo "TAG is required" && exit 1)
	docker pull -q $(GHCR)-backend:$(TAG)
	docker pull -q $(GHCR)-nginx:$(TAG)
	docker tag $(GHCR)-backend:$(TAG) angaba/backend:latest
	docker tag $(GHCR)-nginx:$(TAG) angaba/nginx:latest
	docker rmi $(GHCR)-backend:$(TAG) $(GHCR)-nginx:$(TAG)
	@# media_data is a bind-backed named volume: Docker won't create its folder.
	@# volumes/ may already be root-owned (Docker made it for postgres/redis): mkdir via Docker then.
	test -d volumes/media || mkdir -p volumes/media 2>/dev/null || docker run --rm -v "$(CURDIR)/volumes:/v" postgres:15-alpine sh -c "mkdir -p /v/media && chown 999:999 /v/media"
	@# The backup image isn't built by CI: build it here the first time (small, ~1 min).
	docker image inspect angaba/pg-backup:latest >/dev/null 2>&1 || $(DOCKER_COMPOSE) build postgres-backup
	@# Data services keep running; Compose only touches them if their config changed.
	$(DOCKER_COMPOSE) up -d --no-build db redis rabbitmq certbot postgres-backup
	@# Migrate while the old containers still serve. Migrations must therefore work
	@# with the previous code too (drop or rename columns one deploy later).
	$(DOCKER_COMPOSE) run --rm -T --no-deps migrate </dev/null
	$(DOCKER_COMPOSE) up -d --no-build --no-deps --wait --wait-timeout 240 web websocket
	@# nginx resolves web/websocket once at startup: reload so it finds the new containers.
	$(DOCKER_COMPOSE) exec -T nginx nginx -s reload </dev/null || true
	$(DOCKER_COMPOSE) up -d --no-build --no-deps nginx
	$(DOCKER_COMPOSE) up -d --no-build --no-deps celery celery-critical celery-insights celery-beat
	docker image prune -f
	$(DOCKER_COMPOSE) ps

deploy-ci: ## Fallback: build on the droplet (slow). GitHub Actions uses deploy-images
	@echo "🚀 CI Deploy..."
	git pull origin master
	# Build images while the current containers keep serving, so the site is only
	# down for the restart below (seconds), not for the whole image build (~6 min).
	docker compose -f docker-compose.yml -p angaba build
	docker compose -f docker-compose.yml -p angaba down --remove-orphans
	@docker rm -f angaba_certbot angaba_db angaba_redis angaba_rabbitmq \
		angaba_migrate angaba_web angaba_celery angaba_celery_critical angaba_celery_beat \
		angaba_nginx angaba_pg_backup 2>/dev/null || true
	# Images were built above — no --build here, or every image is rebuilt a second time.
	docker compose -f docker-compose.yml -p angaba up -d

deploy-backup: ## Backup production DB before deploy
	@echo "$(GREEN)💾 Backing up production database...$(NC)"
	@ssh $(REMOTE_USER)@$(REMOTE_HOST) "cd $(PROJECT_DIR) && make db-backup"
	@echo "$(GREEN)✅ Backup complete!$(NC)"

server-shell: ## SSH into production server
	@echo "$(BLUE)🔐 Connecting to production server...$(NC)"
	ssh $(REMOTE_USER)@$(REMOTE_HOST)

deploy-full-remote: deploy-backup deploy ## Backup then deploy to production

# ============================================================================
# Help
# ============================================================================

help: ## Show this help message
	@echo "$(BLUE)╔═══════════════════════════════════════════════════════════╗$(NC)"
	@echo "$(BLUE)║              Lendpoint Production Makefile               ║$(NC)"
	@echo "$(BLUE)╚═══════════════════════════════════════════════════════════╝$(NC)"
	@echo ""
	@echo "$(GREEN)Quick Start Commands:$(NC)"
	@echo "  $(YELLOW)make init$(NC)           - First time setup"
	@echo "  $(YELLOW)make up$(NC)             - Start all services"
	@echo "  $(YELLOW)make down$(NC)           - Stop all services"
	@echo "  $(YELLOW)make logs$(NC)           - View logs"
	@echo "  $(YELLOW)make db-schemas$(NC)     - List tenant schemas"
	@echo "  $(YELLOW)make health$(NC)         - Full health check including backup status"
	@echo ""
	@echo "$(RED)⚠️  Destructive Commands (require explicit confirmation):$(NC)"
	@echo "  $(RED)make clean$(NC)                  - Remove containers/images (data safe)"
	@echo "  $(RED)make clean-all-DANGEROUS$(NC)    - ☠️  Delete EVERYTHING including database"
	@echo ""
	@echo "$(GREEN)Available Commands:$(NC)"
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "  $(YELLOW)%-25s$(NC) %s\n", $$1, $$2}'
	@echo ""
