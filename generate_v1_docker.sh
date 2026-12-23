#!/bin/sh
set -eu

cd "$(dirname "$0")"

start_date=""
end_date=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --start-date)
      start_date="$2"
      shift 2
      ;;
    --end-date)
      end_date="$2"
      shift 2
      ;;
    *)
      echo "Option inconnue: $1" >&2
      exit 2
      ;;
  esac
done

if [ -z "$start_date" ] || [ -z "$end_date" ]; then
  echo "Usage: $0 --start-date YYYY-MM-DD --end-date YYYY-MM-DD" >&2
  exit 2
fi

docker compose run --rm refresh-token
docker compose run --rm report --start-date "$start_date" --end-date "$end_date"
