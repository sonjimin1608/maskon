import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:maskon_mask_core/maskon_mask_core.dart';

import 'face_mesh_painter.dart';
import 'mask_debug_overlay.dart';

class MaskCameraPreview extends StatelessWidget {
  const MaskCameraPreview({
    super.key,
    required this.cameraTextureId,
    required this.targetAspectRatio,
    required this.cameraAspectRatio,
    required this.faces,
    required this.analysisImageSize,
    required this.isFrontCamera,
    required this.showDebugMesh,
    this.maskDebugSnapshot,
  });

  final int cameraTextureId;
  final double targetAspectRatio;
  final double cameraAspectRatio;
  final ValueListenable<List<NativeFaceMesh>> faces;
  final Size? analysisImageSize;
  final bool isFrontCamera;
  final bool showDebugMesh;
  final MaskDebugSnapshot? maskDebugSnapshot;

  @override
  Widget build(BuildContext context) {
    return Container(
      color: Colors.black,
      alignment: Alignment.center,
      child: AspectRatio(
        aspectRatio: targetAspectRatio,
        child: ClipRect(
          child: OverflowBox(
            alignment: Alignment.center,
            child: FittedBox(
              fit: BoxFit.cover,
              child: SizedBox(
                width: 100,
                height: 100 / cameraAspectRatio,
                child: AspectRatio(
                  aspectRatio: cameraAspectRatio,
                  child: Stack(
                    fit: StackFit.expand,
                    children: [
                      Texture(textureId: cameraTextureId),
                      if (maskDebugSnapshot != null)
                        Positioned.fill(
                          child: IgnorePointer(
                            child: CustomPaint(
                              size: Size.infinite,
                              painter: MaskDebugOverlayPainter(
                                snapshot: maskDebugSnapshot!,
                              ),
                            ),
                          ),
                        ),
                      if (showDebugMesh && analysisImageSize != null)
                        Positioned.fill(
                          child: ValueListenableBuilder<List<NativeFaceMesh>>(
                            valueListenable: faces,
                            builder: (context, value, child) {
                              return CustomPaint(
                                size: Size.infinite,
                                painter: FaceMeshPainter(
                                  faces: value,
                                  analysisImageSize: analysisImageSize!,
                                  isFrontCamera: isFrontCamera,
                                ),
                              );
                            },
                          ),
                        ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
