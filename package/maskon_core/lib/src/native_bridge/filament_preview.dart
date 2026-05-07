import 'package:flutter/widgets.dart';

import 'channels.dart';

class FilamentPreview extends StatelessWidget {
  const FilamentPreview({super.key});

  @override
  Widget build(BuildContext context) {
    return const AndroidView(
      viewType: MaskonChannels.filamentViewType,
      layoutDirection: TextDirection.ltr,
    );
  }
}
