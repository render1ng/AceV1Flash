// Parse the growing score outside the UI thread. The page still draws the views.
importScripts("/abcjs.js");
const parser = import("/score.js");
self.onmessage = async ({data}) => {
  const {source, closed, epoch} = data;
  try {
    const {inspectABC} = await parser;
    self.postMessage({model:inspectABC(source, closed), closed, epoch});
  } catch (error) {
    self.postMessage({error:error.message, closed, epoch});
  }
};
