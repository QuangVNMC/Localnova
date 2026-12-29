for t in iptables ip6tables; do
  $t -t nat -N STRINOVA 2>/dev/null
  $t -t nat -F STRINOVA
  $t -t nat -C OUTPUT -j STRINOVA 2>/dev/null || $t -t nat -A OUTPUT -j STRINOVA
  $t -t nat -A STRINOVA -p tcp --dport 11001 -j REDIRECT --to-ports 11001
  $t -t nat -A STRINOVA -p tcp --dport 11002 -j REDIRECT --to-ports 11002
  $t -t nat -A STRINOVA -p udp --dport 11001 -j REDIRECT --to-ports 11001
  $t -t nat -A STRINOVA -p udp --dport 11002 -j REDIRECT --to-ports 11002
  $t -t nat -A STRINOVA -p udp --dport 8700 -j REDIRECT --to-ports 8700
done
echo RULES_OK
