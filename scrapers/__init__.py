"""Scrapers de portales inmobiliarios."""

from scrapers.base import BaseScraper, Listing, PropertyType
from scrapers.kamernet import KamernetScraper
from scrapers.mock import MockScraper

__all__ = ["BaseScraper", "KamernetScraper", "Listing", "MockScraper", "PropertyType"]
