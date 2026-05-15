import 'package:flutter/material.dart';

class AnimatedStatusDots extends StatefulWidget {
  const AnimatedStatusDots({super.key, this.style});

  final TextStyle? style;

  @override
  State<AnimatedStatusDots> createState() => _AnimatedStatusDotsState();
}

class _AnimatedStatusDotsState extends State<AnimatedStatusDots>
    with SingleTickerProviderStateMixin {
  late final AnimationController _controller;

  @override
  void initState() {
    super.initState();
    _controller = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 1200),
    )..repeat();
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      width: 34,
      child: AnimatedBuilder(
        animation: _controller,
        builder: (context, _) {
          final dotCount = (_controller.value * 4).floor().clamp(0, 3);
          final dots = dotCount == 0
              ? ''
              : List.filled(dotCount, '.').join(' ');
          return Text(dots, maxLines: 1, style: widget.style);
        },
      ),
    );
  }
}
