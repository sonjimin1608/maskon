import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';
import 'package:uuid/uuid.dart';

class LocalMaskBundleValidation {
  const LocalMaskBundleValidation({required this.errors});

  final List<String> errors;

  bool get isValid => errors.isEmpty;
}

class LocalMaskBundleException implements Exception {
  const LocalMaskBundleException(this.message);

  final String message;

  @override
  String toString() => message;
}

class LocalMaskEntry {
  const LocalMaskEntry({
    required this.maskId,
    required this.name,
    required this.bundleDir,
    required this.createdAt,
    this.identityId,
    this.identityHandle,
    this.sourceImagePath,
  });

  final String maskId;
  final String name;
  final String bundleDir;
  final DateTime createdAt;
  final String? identityId;
  final String? identityHandle;
  final String? sourceImagePath;

  File get manifestFile => File(p.join(bundleDir, 'mask.bundle.json'));

  Map<String, Object?> toJson() => <String, Object?>{
    'maskId': maskId,
    'name': name,
    'bundleDir': bundleDir,
    'createdAt': createdAt.toUtc().toIso8601String(),
    if (identityId != null) 'identityId': identityId,
    if (identityHandle != null) 'identityHandle': identityHandle,
    if (sourceImagePath != null) 'sourceImagePath': sourceImagePath,
  };

  static LocalMaskEntry? fromJson(Map<String, Object?> json, Directory dir) {
    final maskId = json['maskId'] as String?;
    final name = json['name'] as String?;
    final createdAtRaw = json['createdAt'] as String?;
    if (maskId == null || name == null || createdAtRaw == null) return null;
    final createdAt = DateTime.tryParse(createdAtRaw);
    if (createdAt == null) return null;
    return LocalMaskEntry(
      maskId: maskId,
      name: name,
      bundleDir: (json['bundleDir'] as String?) ?? dir.path,
      createdAt: createdAt,
      identityId: json['identityId'] as String?,
      identityHandle: json['identityHandle'] as String?,
      sourceImagePath: json['sourceImagePath'] as String?,
    );
  }
}

class LocalMaskLibrary {
  const LocalMaskLibrary({Future<Directory> Function()? rootDirectoryFactory})
    : _rootDirectoryFactory = rootDirectoryFactory;

  static const String rootFolderName = 'generated_masks';
  static const String metaFileName = 'meta.json';
  static const String manifestFileName = 'mask.bundle.json';
  static const String rigFileName = 'mask.rig.json';
  static const String faceImageFileName = 'mask.face.jpg';
  static const String indicesFileName = 'mask.indices.bin';
  static const String uvsFileName = 'mask.uvs.bin';
  static const String parentMapFileName = 'mask.parent_map.bin';
  static const String materialFileName = 'canonical_unlit.filamat';
  static const List<String> requiredRuntimeFiles = <String>[
    rigFileName,
    faceImageFileName,
    indicesFileName,
    uvsFileName,
    parentMapFileName,
    materialFileName,
  ];

  final Future<Directory> Function()? _rootDirectoryFactory;
  static const Uuid _uuid = Uuid();

  String newMaskId() => 'local_${_uuid.v4()}';

  Future<Directory> rootDirectory() async {
    final override = _rootDirectoryFactory;
    if (override != null) {
      final root = await override();
      if (!await root.exists()) {
        await root.create(recursive: true);
      }
      return root;
    }
    final docs = await getApplicationDocumentsDirectory();
    final root = Directory(p.join(docs.path, rootFolderName));
    if (!await root.exists()) {
      await root.create(recursive: true);
    }
    return root;
  }

  Future<Directory> createBundleDirectory(String maskId) async {
    final root = await rootDirectory();
    final dir = Directory(p.join(root.path, maskId));
    if (!await dir.exists()) {
      await dir.create(recursive: true);
    }
    return dir;
  }

  Future<LocalMaskEntry?> findById(String maskId) async {
    final root = await rootDirectory();
    final dir = Directory(p.join(root.path, maskId));
    final meta = File(p.join(dir.path, metaFileName));
    final manifest = File(p.join(dir.path, manifestFileName));
    if (!await meta.exists() || !await manifest.exists()) return null;
    try {
      final decoded = jsonDecode(await meta.readAsString());
      if (decoded is! Map) return null;
      return LocalMaskEntry.fromJson(decoded.cast<String, Object?>(), dir);
    } catch (_) {
      return null;
    }
  }

  Future<LocalMaskEntry> saveMetadata({
    required String maskId,
    required String bundleDir,
    required String name,
    String? sourceImagePath,
    String? identityId,
    String? identityHandle,
    DateTime? createdAt,
  }) async {
    final dir = Directory(bundleDir);
    final entry = LocalMaskEntry(
      maskId: maskId,
      name: name,
      bundleDir: dir.path,
      createdAt: (createdAt ?? DateTime.now()).toUtc(),
      identityId: identityId,
      identityHandle: identityHandle,
      sourceImagePath: sourceImagePath,
    );
    await File(p.join(dir.path, metaFileName)).writeAsString(
      const JsonEncoder.withIndent('  ').convert(entry.toJson()),
      flush: true,
    );
    return entry;
  }

  Future<LocalMaskEntry> cacheBundle({
    required String maskId,
    required Directory bundleDir,
    required String name,
    String? sourceImagePath,
    String? identityId,
    String? identityHandle,
  }) async {
    final validation = await validateBundleDirectory(
      bundleDir,
      expectedMaskId: maskId,
    );
    if (!validation.isValid) {
      throw LocalMaskBundleException(validation.errors.join('\n'));
    }
    return saveMetadata(
      maskId: maskId,
      bundleDir: bundleDir.path,
      name: name,
      identityId: identityId,
      identityHandle: identityHandle,
      sourceImagePath:
          sourceImagePath ?? p.join(bundleDir.path, faceImageFileName),
    );
  }

  Future<LocalMaskBundleValidation> validateBundle(LocalMaskEntry entry) async {
    return validateBundleDirectory(
      Directory(entry.bundleDir),
      expectedMaskId: entry.maskId,
    );
  }

  Future<LocalMaskBundleValidation> validateBundleDirectory(
    Directory dir, {
    String? expectedMaskId,
  }) async {
    final errors = <String>[];
    final manifest = File(p.join(dir.path, manifestFileName));
    if (!await manifest.exists()) {
      return const LocalMaskBundleValidation(
        errors: <String>['missing mask.bundle.json'],
      );
    }

    Map<String, Object?> root;
    try {
      final decoded = jsonDecode(await manifest.readAsString());
      if (decoded is! Map) {
        return const LocalMaskBundleValidation(
          errors: <String>['mask.bundle.json must be a JSON object'],
        );
      }
      root = decoded.cast<String, Object?>();
    } catch (e) {
      return LocalMaskBundleValidation(
        errors: <String>['invalid mask.bundle.json: $e'],
      );
    }

    final manifestMaskId = root['maskId'];
    if (expectedMaskId != null &&
        manifestMaskId is String &&
        manifestMaskId != expectedMaskId) {
      errors.add('manifest maskId $manifestMaskId != $expectedMaskId');
    }

    final files = root['files'];
    if (files is! Map) {
      errors.add('manifest files must be a JSON object');
      return LocalMaskBundleValidation(errors: errors);
    }
    final fileSpecs = files.cast<String, Object?>();

    for (final name in requiredRuntimeFiles) {
      final spec = fileSpecs[name];
      if (spec is! Map) {
        errors.add('missing manifest spec for $name');
        continue;
      }
      final specMap = spec.cast<String, Object?>();
      final file = File(p.join(dir.path, name));
      if (!await file.exists()) {
        errors.add('missing runtime file $name');
        continue;
      }

      final expectedBytes = specMap['bytes'];
      final actualBytes = await file.length();
      if (expectedBytes is num && expectedBytes.toInt() != actualBytes) {
        errors.add('size mismatch for $name');
      }

      final expectedSha = specMap['sha256'];
      if (expectedSha is! String || expectedSha.isEmpty) {
        errors.add('missing sha256 for $name');
        continue;
      }
      final actualSha = await _sha256File(file);
      if (expectedSha.toLowerCase() != actualSha) {
        errors.add('sha256 mismatch for $name');
      }
    }

    return LocalMaskBundleValidation(errors: errors);
  }

  Future<List<LocalMaskEntry>> listMasks() async {
    final root = await rootDirectory();
    final entries = <LocalMaskEntry>[];
    await for (final entity in root.list(followLinks: false)) {
      if (entity is! Directory) continue;
      final meta = File(p.join(entity.path, metaFileName));
      final manifest = File(p.join(entity.path, manifestFileName));
      if (!await meta.exists() || !await manifest.exists()) continue;
      try {
        final decoded = jsonDecode(await meta.readAsString());
        if (decoded is! Map) continue;
        final entry = LocalMaskEntry.fromJson(
          decoded.cast<String, Object?>(),
          entity,
        );
        if (entry != null) entries.add(entry);
      } catch (_) {
        continue;
      }
    }
    entries.sort((a, b) => b.createdAt.compareTo(a.createdAt));
    return entries;
  }

  Future<String> _sha256File(File file) async {
    final bytes = await file.readAsBytes();
    return sha256.convert(bytes).toString();
  }
}
