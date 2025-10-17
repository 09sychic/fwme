#!/usr/bin/env python3
"""
Downloads Organizer - Python Version (Enhanced)
Purpose: Smart downloads folder organization with folder preservation, undo support, and advanced features
"""

import os
import sys
import hashlib
import json
import shutil
import re
import argparse
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Set, Optional, Tuple
from collections import defaultdict
import platform

# ==================== CONFIGURATION ====================

class Config:
    """Centralized configuration with smart defaults"""
    def __init__(self):
        self.downloads_path = self._get_downloads_path()
        self.script_dir = Path(__file__).parent
        self.debug_log = self.script_dir / "downloads-organizer-debug.log"
        self.error_log = self.script_dir / "downloads-organizer-errors.log"
        self.undo_log = self.script_dir / "downloads-organizer-undo.json"
        self.config_file = self.script_dir / "downloads-organizer-config.json"
        
        # Features
        self.enable_duplicate_detection = True
        self.enable_filename_processing = False  # Disabled by default (caused issues)
        self.enable_folder_preservation = True  # NEW: Don't break up folders
        self.enable_dry_run = False  # Preview mode
        self.enable_undo_log = True  # Track all operations
        self.max_filename_length = 200  # Increased
        
        # Folder detection thresholds
        self.min_files_for_folder_preservation = 3  # If folder has 3+ files, keep together
        self.folder_size_threshold_mb = 50  # Folders >50MB likely installations
        
        # Skip patterns
        self.skip_extensions = {
            'tmp', 'crdownload', 'part', 'filepart', 'download', 
            'opdownload', '!qb', 'bc!', 'dlm', 'partial'
        }
        
        # Folders to never organize (game installations, etc.)
        self.excluded_folders = {
            'steam', 'games', 'programs', 'applications', 'installers',
            'node_modules', '.git', '__pycache__', 'venv', 'env'
        }
        
        self.load_custom_config()
    
    def _get_downloads_path(self) -> Path:
        """Cross-platform downloads folder detection"""
        if platform.system() == "Windows":
            return Path.home() / "Downloads"
        elif platform.system() == "Darwin":  # macOS
            return Path.home() / "Downloads"
        else:  # Linux
            return Path.home() / "Downloads"
    
    def load_custom_config(self):
        """Load user customizations from config file"""
        if self.config_file.exists():
            try:
                with open(self.config_file, 'r') as f:
                    custom = json.load(f)
                    for key, value in custom.items():
                        if hasattr(self, key):
                            setattr(self, key, value)
            except Exception as e:
                print(f"Warning: Could not load config: {e}")
    
    def save_config(self):
        """Save current configuration"""
        config_dict = {
            'enable_duplicate_detection': self.enable_duplicate_detection,
            'enable_filename_processing': self.enable_filename_processing,
            'enable_folder_preservation': self.enable_folder_preservation,
            'max_filename_length': self.max_filename_length,
            'excluded_folders': list(self.excluded_folders)
        }
        with open(self.config_file, 'w') as f:
            json.dump(config_dict, f, indent=2)


# ==================== LOGGING ====================

class Logger:
    """Enhanced logging with multiple outputs"""
    def __init__(self, config: Config):
        self.config = config
        self.operations: List[Dict] = []  # For undo functionality
        self._init_logs()
    
    def _init_logs(self):
        """Initialize log files"""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        for log_file in [self.config.debug_log, self.config.error_log]:
            with open(log_file, 'w', encoding='utf-8') as f:
                f.write(f"=== Downloads Organizer Log - Started {timestamp} ===\n\n")
    
    def debug(self, message: str):
        """Debug logging"""
        entry = f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} DEBUG: {message}\n"
        with open(self.config.debug_log, 'a', encoding='utf-8') as f:
            f.write(entry)
        print(message)
    
    def error(self, message: str, exception: Optional[Exception] = None):
        """Error logging"""
        entry = f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ERROR: {message}\n"
        if exception:
            entry += f"Exception: {str(exception)}\n"
        with open(self.config.error_log, 'a', encoding='utf-8') as f:
            f.write(entry)
        print(f"❌ ERROR: {message}", file=sys.stderr)
    
    def log_operation(self, operation: Dict):
        """Log operation for undo functionality"""
        if self.config.enable_undo_log:
            self.operations.append(operation)
    
    def save_undo_log(self):
        """Save operations to undo log"""
        if self.operations:
            with open(self.config.undo_log, 'w', encoding='utf-8') as f:
                json.dump({
                    'timestamp': datetime.now().isoformat(),
                    'operations': self.operations
                }, f, indent=2)
            print(f"\n✅ Undo log saved: {self.config.undo_log}")


# ==================== CATEGORY DEFINITIONS ====================

FOLDER_STRUCTURE = {
    "Documents/Word": ["doc", "docx", "dot", "dotx", "docm", "dotm"],
    "Documents/Excel": ["xls", "xlsx", "csv", "xlsm", "ods", "xlsb", "xltx", "xltm", "numbers"],
    "Documents/PowerPoint": ["ppt", "pptx", "pps", "odp", "pptm", "ppsx", "ppsm", "potx", "key"],
    "Documents/PDF": ["pdf"],
    "Documents/Text": ["txt", "rtf", "md", "tex", "readme", "changelog", "license"],
    "Documents/Ebooks": ["epub", "mobi", "azw3", "fb2", "lit", "azw", "prc", "lrf", "pdb", "cbr", "cbz"],
    
    "Images/Photos": ["jpg", "jpeg", "png", "gif", "bmp", "tif", "tiff", "webp", "heic", "avif"],
    "Images/Raw": ["arw", "raw", "rw2", "cr2", "nef", "orf", "raf", "dng", "sr2", "pef"],
    "Images/Vector": ["svg", "ai", "eps", "cdr"],
    "Images/Design": ["psd", "xd", "fig", "sketch", "indd"],
    
    "Audio/Music": ["mp3", "flac", "wav", "aac", "ogg", "m4a", "wma", "opus"],
    "Audio/Audiobooks": ["m4b", "aa", "aax"],
    
    "Video/Movies": ["mp4", "mkv", "avi", "mov", "wmv", "mpg", "mpeg", "m4v"],
    "Video/Clips": ["webm", "flv", "3gp"],
    "Video/Subtitles": ["srt", "ass", "vtt", "sub"],
    
    "Archives": ["zip", "rar", "7z", "tar", "gz", "bz2", "xz"],
    "Archives/Disk": ["iso", "img", "dmg"],
    
    "Programs/Windows": ["exe", "msi"],
    "Programs/Mac": ["dmg", "pkg", "app"],
    "Programs/Mobile": ["apk", "ipa"],
    
    "Code/Web": ["html", "css", "js", "ts", "jsx", "tsx", "vue", "php"],
    "Code/Languages": ["py", "java", "cs", "cpp", "c", "go", "rs", "rb", "swift"],
    "Code/Data": ["json", "xml", "yaml", "yml", "toml", "ini"],
    
    "Torrents": ["torrent"],
    "Fonts": ["ttf", "otf", "woff", "woff2"],
}


# ==================== CORE ORGANIZER ====================

class DownloadsOrganizer:
    """Main organizer with folder preservation and smart categorization"""
    
    def __init__(self, config: Config, logger: Logger):
        self.config = config
        self.logger = logger
        self.extension_map = self._build_extension_map()
        self.hash_cache: Dict[str, str] = {}
        self.stats = defaultdict(int)
        self.folders_to_preserve: Set[Path] = set()
    
    def _build_extension_map(self) -> Dict[str, str]:
        """Build reverse lookup from extension to folder"""
        ext_map = {}
        for folder, extensions in FOLDER_STRUCTURE.items():
            for ext in extensions:
                ext_map[ext.lower()] = folder
        return ext_map
    
    def _is_excluded_folder(self, path: Path) -> bool:
        """Check if folder should be excluded from organization"""
        path_lower = path.name.lower()
        return any(excluded in path_lower for excluded in self.config.excluded_folders)
    
    def _detect_folder_groups(self, files: List[Path]) -> Set[Path]:
        """Detect folders that should be kept together (game installations, etc.)"""
        folder_stats = defaultdict(lambda: {'count': 0, 'size': 0, 'extensions': set()})
        
        for file in files:
            parent = file.parent
            if parent == self.config.downloads_path:
                continue  # Skip root files
            
            folder_stats[parent]['count'] += 1
            folder_stats[parent]['size'] += file.stat().st_size
            folder_stats[parent]['extensions'].add(file.suffix.lower())
        
        preserve = set()
        for folder, stats in folder_stats.items():
            # Preserve if:
            # 1. Has many files
            # 2. Large total size (likely installation)
            # 3. Mixed file types (executable + data files)
            # 4. Explicitly excluded folder name
            if (stats['count'] >= self.config.min_files_for_folder_preservation or
                stats['size'] > self.config.folder_size_threshold_mb * 1024 * 1024 or
                self._is_excluded_folder(folder) or
                ('.exe' in stats['extensions'] and len(stats['extensions']) > 3)):
                preserve.add(folder)
                self.logger.debug(f"🛡️ Preserving folder: {folder.name} ({stats['count']} files, {stats['size']//1024//1024}MB)")
        
        return preserve
    
    def _get_file_hash(self, path: Path) -> Optional[str]:
        """Fast MD5 hash for duplicate detection"""
        if not self.config.enable_duplicate_detection:
            return None
        
        try:
            hasher = hashlib.md5()
            with open(path, 'rb') as f:
                # Read in chunks for large files
                for chunk in iter(lambda: f.read(8192), b''):
                    hasher.update(chunk)
            return hasher.hexdigest()
        except Exception as e:
            self.logger.error(f"Hash failed for {path}", e)
            return None
    
    def _is_duplicate(self, path: Path, file_hash: str) -> bool:
        """Check if file is duplicate"""
        if file_hash in self.hash_cache:
            existing = self.hash_cache[file_hash]
            if Path(existing).exists():
                self.logger.debug(f"Duplicate found: {path.name} == {existing}")
                return True
        self.hash_cache[file_hash] = str(path)
        return False
    
    def _categorize_file(self, file: Path) -> Optional[str]:
        """Smart categorization with context-aware naming"""
        ext = file.suffix.lstrip('.').lower()
        name_lower = file.stem.lower()
        
        # Check extension map
        if ext in self.extension_map:
            base_category = self.extension_map[ext]
            
            # Context-based refinement
            if 'screenshot' in name_lower or 'screen' in name_lower:
                return "Images/Screenshots"
            elif re.search(r's\d+e\d+|season|episode', name_lower) and 'Video' in base_category:
                return "Video/Series"
            elif any(word in name_lower for word in ['report', 'analysis', 'quarterly']):
                return "Documents/Reports"
            
            return base_category
        
        return "Miscellaneous"
    
    def organize(self, dry_run: bool = False):
        """Main organization logic"""
        self.logger.debug("=" * 60)
        self.logger.debug("DOWNLOADS ORGANIZER STARTING")
        self.logger.debug(f"Mode: {'DRY RUN (Preview)' if dry_run else 'LIVE'}")
        self.logger.debug("=" * 60)
        
        # Scan files
        all_files = []
        for item in self.config.downloads_path.rglob('*'):
            if item.is_file() and not item.name.startswith('.'):
                all_files.append(item)
        
        self.logger.debug(f"Found {len(all_files)} files")
        
        # Detect folders to preserve
        if self.config.enable_folder_preservation:
            self.folders_to_preserve = self._detect_folder_groups(all_files)
        
        # Process files
        for i, file in enumerate(all_files, 1):
            try:
                progress = f"[{i}/{len(all_files)} - {i*100//len(all_files)}%]"
                
                # Skip temp files
                ext = file.suffix.lstrip('.').lower()
                if ext in self.config.skip_extensions:
                    self.stats['skipped_temp'] += 1
                    continue
                
                # Skip if in preserved folder
                if any(file.is_relative_to(folder) for folder in self.folders_to_preserve):
                    self.stats['skipped_preserved'] += 1
                    self.logger.debug(f"{progress} Skipped (preserved folder): {file.name}")
                    continue
                
                # Duplicate check
                if self.config.enable_duplicate_detection:
                    file_hash = self._get_file_hash(file)
                    if file_hash and self._is_duplicate(file, file_hash):
                        self.stats['duplicates'] += 1
                        continue
                
                # Categorize
                category = self._categorize_file(file)
                dest_dir = self.config.downloads_path / category
                
                # Skip if already in correct location
                if file.parent == dest_dir:
                    self.stats['already_organized'] += 1
                    continue
                
                # Prepare destination
                dest_file = dest_dir / file.name
                
                # Handle name conflicts
                counter = 1
                while dest_file.exists():
                    stem = file.stem
                    dest_file = dest_dir / f"{stem}_{counter}{file.suffix}"
                    counter += 1
                
                # Execute or preview
                if dry_run:
                    print(f"{progress} WOULD MOVE: {file.relative_to(self.config.downloads_path)} → {category}/")
                    self.stats['would_move'] += 1
                else:
                    dest_dir.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(file), str(dest_file))
                    self.logger.debug(f"{progress} Moved: {file.name} → {category}/")
                    self.stats['moved'] += 1
                    
                    # Log for undo
                    self.logger.log_operation({
                        'action': 'move',
                        'source': str(file),
                        'destination': str(dest_file),
                        'timestamp': datetime.now().isoformat()
                    })
            
            except Exception as e:
                self.logger.error(f"Failed processing {file}", e)
                self.stats['errors'] += 1
        
        # Save undo log
        if not dry_run:
            self.logger.save_undo_log()
        
        self._print_summary(dry_run)
    
    def _print_summary(self, dry_run: bool):
        """Print operation summary"""
        print("\n" + "=" * 60)
        print(f"{'PREVIEW' if dry_run else 'ORGANIZATION'} COMPLETE")
        print("=" * 60)
        
        if dry_run:
            print(f"Files that would be moved: {self.stats['would_move']}")
        else:
            print(f"✅ Files moved: {self.stats['moved']}")
        
        print(f"Skipped (preserved folders): {self.stats['skipped_preserved']}")
        print(f"Skipped (duplicates): {self.stats['duplicates']}")
        print(f"Skipped (temp files): {self.stats['skipped_temp']}")
        print(f"Already organized: {self.stats['already_organized']}")
        print(f"❌ Errors: {self.stats['errors']}")
        print("=" * 60)
        
        if dry_run:
            print("\n💡 This was a preview. Run without --dry-run to execute.")
        else:
            print(f"\n📝 Logs: {self.config.debug_log}")
            print(f"↩️  Undo: python {__file__} --undo")


# ==================== UNDO FUNCTIONALITY ====================

def undo_operations(config: Config, logger: Logger):
    """Undo last organization operation"""
    if not config.undo_log.exists():
        print("❌ No undo log found. Nothing to undo.")
        return
    
    try:
        with open(config.undo_log, 'r') as f:
            data = json.load(f)
        
        operations = data.get('operations', [])
        print(f"Found {len(operations)} operations to undo from {data['timestamp']}")
        
        confirm = input("Undo these operations? (yes/no): ")
        if confirm.lower() != 'yes':
            print("Undo cancelled.")
            return
        
        success = 0
        failed = 0
        
        for op in reversed(operations):  # Undo in reverse order
            try:
                src = Path(op['destination'])
                dst = Path(op['source'])
                
                if src.exists():
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(src), str(dst))
                    success += 1
                else:
                    logger.error(f"Cannot undo: {src} not found")
                    failed += 1
            except Exception as e:
                logger.error(f"Undo failed for {op}", e)
                failed += 1
        
        print(f"\n✅ Undone: {success} operations")
        print(f"❌ Failed: {failed} operations")
        
        # Archive undo log
        archive = config.undo_log.with_suffix('.json.undone')
        shutil.move(str(config.undo_log), str(archive))
        print(f"Undo log archived: {archive}")
    
    except Exception as e:
        logger.error("Undo failed", e)


# ==================== CLI ====================

def main():
    parser = argparse.ArgumentParser(description="Smart Downloads Organizer with folder preservation")
    parser.add_argument('--dry-run', action='store_true', help='Preview changes without moving files')
    parser.add_argument('--undo', action='store_true', help='Undo last organization')
    parser.add_argument('--config', action='store_true', help='Create/edit configuration file')
    parser.add_argument('--no-folder-preservation', action='store_true', help='Disable folder preservation')
    
    args = parser.parse_args()
    
    config = Config()
    logger = Logger(config)
    
    if args.config:
        config.save_config()
        print(f"✅ Configuration saved: {config.config_file}")
        print("Edit this file to customize behavior.")
        return
    
    if args.undo:
        undo_operations(config, logger)
        return
    
    if args.no_folder_preservation:
        config.enable_folder_preservation = False
    
    organizer = DownloadsOrganizer(config, logger)
    organizer.organize(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
